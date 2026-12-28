"""등기별로 말소, 일부 말소, 판단 불가와 그 근거를 정한다."""

from backend.analysis.registry.entries import _Entry
from backend.analysis.registry.sections import _Section

_SECTIONS = ("gapgu", "eulgu")


class _State:
    """등기 하나와 그 상태."""

    def __init__(self, gu: str, entry: _Entry) -> None:
        self.gu = gu
        self.entry = entry
        self.cancelled = False
        self.unknown = False
        self.partial = False
        self.restored = False
        # 상태를 바꾼 등기
        self.evidence: list[_Entry] = []

    def mark(self, name: str, by: _Entry | None = None) -> None:
        setattr(self, name, True)
        if by and by not in self.evidence:
            self.evidence.append(by)


def _states(
    entries: dict[str, list[_Entry]], sections: dict[str, _Section | None]
) -> tuple[list[_State], bool]:
    """상태 목록과, 소유권 말소의 대상을 알 수 없는지를 돌려준다."""
    states = [_State(gu, entry) for gu in _SECTIONS for entry in entries[gu]]
    owner_unclear = False
    for state in states:
        entry = state.entry
        if entry.action not in ("cancel", "restore", "unclear"):
            continue
        gu = state.gu
        if "갑구" in entry.purpose:
            gu = "gapgu"
        elif "을구" in entry.purpose:
            gu = "eulgu"
        same = [
            s
            for s in states
            if s.gu == gu and s.entry.action in ("right", "own", "change", "rename")
        ]
        pointed = [s for s in same if s.entry.rank in entry.targets]
        if entry.action == "unclear":
            for target in pointed:
                target.mark("unknown", entry)
                owner_unclear |= target.entry.kind == "own"
            continue
        matched, missed = [], False
        for rank in entry.targets:
            hits = [s for s in pointed if s.entry.rank == rank]
            fits = [s for s in hits if entry.kind in (None, s.entry.kind)]
            matched += fits
            missed |= not fits
        if entry.action == "restore":
            for target in matched:
                target.cancelled = False
                target.mark("restored", entry)
            continue
        for target in matched:
            # 지분이나 담보 일부만 없앤 등기는 권리를 남긴다.
            partial = "일부" in entry.purpose or (
                "지분" in entry.purpose and "지분" not in target.entry.purpose
            )
            target.mark("partial" if partial else "cancelled", entry)
        if missed or not entry.targets:
            doubtful = [
                s
                for s in same
                if entry.kind is None or s.entry.kind == entry.kind or s in pointed
            ]
            for target in doubtful:
                target.mark("unknown", entry)
            if gu == "gapgu":
                owner_unclear |= entry.kind in (None, "own")
    _related(states)
    _unreadable(states, sections)
    return states, owner_unclear


def _related(states: list[_State]) -> None:
    """본등기가 된 가등기와, 주등기가 말소된 '기타' 권리는 확정하지 않는다."""
    owned = {(s.gu, s.entry.rank): s for s in states if s.entry.action == "own"}
    for state in states:
        entry = state.entry
        if entry.action != "right":
            continue
        if entry.kind == "가등기" and (main := owned.get((state.gu, entry.rank))):
            state.mark("unknown", main.entry)
        if entry.kind != "기타":
            continue
        ranks = {*entry.targets, entry.rank.split("-")[0] if "-" in entry.rank else ""}
        for main in states:
            if (
                main is not state
                and main.gu == state.gu
                and main.entry.rank in ranks
                and main.cancelled
                and not state.cancelled
            ):
                state.mark("unknown")
                state.evidence += main.evidence


def _unreadable(states: list[_State], sections: dict[str, _Section | None]) -> None:
    """뒤에 읽지 못한 페이지가 있으면 말소됐을 수 있다."""
    for state in states:
        section = sections[state.gu]
        if state.entry.lines[0].block < section.end_block and not state.cancelled:
            state.mark("unknown")
