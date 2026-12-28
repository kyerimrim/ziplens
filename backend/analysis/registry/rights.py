"""권리 목록 3개, 채권최고액, 목록의 값과 신뢰도를 만든다."""

import re

from backend.analysis.common import _field, _Found, _join, _Line, _spaced
from backend.analysis.registry.cancellation import _State
from backend.analysis.registry.entries import _Entry
from backend.analysis.registry.sections import _Section
from backend.analysis.schemas import Field, Mortgage, Restriction, RightStatus
from backend.analysis.values import _amounts

_MAX_CLAIM = re.compile(_spaced("채권최고액"))
_NEXT_LABEL = re.compile(
    "|".join(
        map(_spaced, ("채무자", "근저당권자", "저당권자", "공동담보", "채권최고액"))
    )
)
_NONE = re.compile(_spaced("기록사항 없음"))

_MORTGAGES = ("근저당권", "저당권")


def _claim(entry: _Entry) -> list[_Found]:
    """등기에 적힌 채권최고액."""
    lines = entry.lines
    for index, line in enumerate(lines):
        if not (match := _MAX_CLAIM.search(line.text)):
            continue
        wrong = []
        for offset in range(3):
            if index + offset >= len(lines):
                break
            rest = lines[index + offset].text[0 if offset else match.end() :]
            next_label = _NEXT_LABEL.search(rest)
            text = rest[: next_label.start() if next_label else 200].strip(" \t:：|")
            source = lines[index : index + offset + 1]
            if values := _amounts(text):
                return [_Found(values[0], source)]
            if text and not wrong:
                wrong = [_Found(None, source)]
            if next_label:
                break
        return wrong
    return []


class _Right:
    """목록에 담을 권리 하나. 요약과 대조한 뒤 모델로 바꾼다."""

    def __init__(
        self,
        gu: str,
        rank: str,
        kind: str,
        sources: list[tuple[_Line, ...]],
        status: RightStatus,
        sure: bool,
        partial: bool = False,
        amount: list[_Found] | None = None,
    ) -> None:
        self.gu = gu
        self.rank = rank
        self.kind = kind
        self.sources = sources
        self.status = status
        self.sure = sure
        self.partial = partial
        self.amount = amount or []
        # 요약과 금액이 다른지
        self.conflict: list[tuple[_Line, ...]] = []

    @property
    def group(self) -> str:
        if self.gu == "gapgu":
            return "gapgu_restrictions"
        return "mortgages" if self.kind in _MORTGAGES else "eulgu_restrictions"

    def text(self) -> str:
        return _source(self.sources)

    def unknown(self, *lines: tuple[_Line, ...]) -> None:
        self.status = RightStatus.UNKNOWN
        self.sure = False
        self.sources += lines


def _source(groups: list[tuple[_Line, ...]]) -> str:
    """등기마다의 원문을 겹치지 않게 잇는다."""
    texts = [_join([x.text.strip() for x in lines], "\n") for lines in groups]
    return _join(list(dict.fromkeys(texts)), "\n")


def _rights(states: list[_State]) -> list[_Right]:
    """권리 등기를 상태, 채권최고액과 함께 모은다."""
    rights = []
    for state in states:
        entry = state.entry
        if entry.action != "right" or entry.kind == "own":
            continue
        kind = entry.kind
        if state.gu == "gapgu" and kind in _MORTGAGES:
            kind = "기타"
        if state.cancelled:
            status = RightStatus.CANCELLED
        elif state.unknown:
            status = RightStatus.UNKNOWN
        else:
            status = RightStatus.ACTIVE
        sources = [entry.lines, *(e.lines for e in state.evidence)]
        amount = []
        if kind in _MORTGAGES:
            # 부기등기로 바뀌었으면 말소되지 않은 마지막 금액을 쓴다.
            changes = [
                s.entry
                for s in states
                if s.gu == state.gu
                and s.entry.action == "change"
                and not s.cancelled
                and (
                    entry.rank in s.entry.targets
                    or s.entry.rank.startswith(f"{entry.rank}-")
                )
            ]
            for change in reversed([entry, *changes]):
                if amount := _claim(change):
                    break
        rights.append(
            _Right(
                state.gu,
                entry.rank,
                kind,
                sources,
                status,
                sure=status != RightStatus.UNKNOWN and not state.restored,
                partial=state.partial and status == RightStatus.ACTIVE,
                amount=amount,
            )
        )
    return rights


def _model(right: _Right, right_id: str) -> Restriction | Mortgage:
    is_text = all(x.method == "text" for lines in right.sources for x in lines)
    values = {
        "right_id": right_id,
        "rank_number": right.rank,
        "kind": right.kind,
        "status": Field[RightStatus](
            value=right.status,
            source_text=right.text(),
            confidence="high" if right.sure and is_text else "low",
        ),
        "partially_cancelled": right.partial,
    }
    if right.group != "mortgages":
        return Restriction(**values)
    if right.conflict:
        amount = Field[int](source_text=_source(right.conflict))
    elif right.amount or right.kind == "근저당권":
        amount = _field(right.amount)
    else:
        amount = None
    return Mortgage(**values, max_claim_amount=amount)


def _lists(
    rights: list[_Right],
    sections: dict[str, _Section | None],
    entries: dict[str, list[_Entry]],
    with_cancelled: bool,
    summary_empty: bool,
) -> dict[str, Field]:
    """목록마다 값과 신뢰도를 정한다. None은 추출 실패, 빈 목록은 권리 없음이다."""
    fields = {}
    for name, gu, prefix in (
        ("gapgu_restrictions", "gapgu", "gapgu"),
        ("mortgages", "eulgu", "mortgage"),
        ("eulgu_restrictions", "eulgu", "eulgu"),
    ):
        items = [r for r in rights if r.group == name]
        section = sections[gu]
        cut = gap = False
        nothing = []
        if section:
            cut = section.cut
            nothing = [x for x in section.lines if _NONE.search(x.text)]
            read = bool(entries[gu] or nothing)
            mains = {e.main for e in entries[gu]}
            gap = with_cancelled and bool(mains) and len(mains) < max(mains)
        else:
            # 본문에 을구가 없어도 요약이 '기록사항 없음'이면 권리가 없다.
            read = gu == "eulgu" and summary_empty
        if not items and (not read or cut or gap):
            fields[name] = Field()
            continue
        sources = [lines for r in items for lines in r.sources]
        sources = sources or [(x,) for x in nothing]
        is_text = all(x.method == "text" for x in (section.lines if section else []))
        sure = read and not cut and not gap and is_text
        fields[name] = Field(
            value=[_model(r, f"{prefix}-{n}") for n, r in enumerate(items, 1)],
            source_text=_source(sources) or None,
            confidence="high" if sure else "low",
        )
    return fields
