"""'주요 등기사항 요약'을 읽어 본문의 권리와 대조한다. 검증에만 쓴다."""

import re
from typing import NamedTuple

from backend.analysis.common import _Line
from backend.analysis.registry.entries import _Entry, _summary_entries
from backend.analysis.registry.rights import _claim, _Right
from backend.analysis.registry.sections import _Section
from backend.analysis.schemas import RightStatus

_GU = re.compile(r"\(\s{0,3}(갑|을)\s{0,3}구\s{0,3}\)")
_OWNER = re.compile(
    r"([가-힣A-Za-z][가-힣A-Za-z·. ]{0,58}?(?:\(주\))?)\s{0,3}"
    r"\(\s{0,3}(?:소유자|공유자|합유자|수탁자)\s{0,3}\)"
)
_NONE = re.compile(r"기\s{0,3}록\s{0,3}사\s{0,3}항\s{0,3}없\s{0,3}음")
# 요약에 없어도 불일치로 보지 않는 종류
_UNLISTED = ("신탁", "기타")


class _Item(NamedTuple):
    gu: str
    rank: str
    kind: str | None
    lines: tuple[_Line, ...]
    entry: _Entry


class _Summary(NamedTuple):
    items: list[_Item]
    owners: list[tuple[str, _Line]]
    # 끝까지 읽은 구
    complete: set[str]
    eulgu_empty: bool


def _read(section: _Section | None) -> _Summary:
    """소유지분, 갑구, 을구의 세 항목을 읽는다."""
    parts: list[tuple[str, list[_Line]]] = []
    owners = []
    for line in section.lines if section else []:
        if match := _GU.search(line.text):
            share = "소유지분현황" in line.text.replace(" ", "")
            gu = "share" if share else "gapgu" if match[1] == "갑" else "eulgu"
            parts.append((gu, []))
        elif parts:
            parts[-1][1].append(line)
            if parts[-1][0] == "share":
                for name in _OWNER.findall(line.text):
                    owners.append(("".join(name.split()), line))
    items, complete, eulgu_empty = [], set(), False
    for index, (gu, lines) in enumerate(parts):
        if gu == "share":
            continue
        entries = _summary_entries(lines)
        for e in entries:
            item = _Item(gu, e.rank, e.kind, e.lines, e)
            # 변경등기 행은 주등기 행에 합치고 바뀐 내용을 쓴다.
            changed = "변경" in e.purpose or "경정" in e.purpose
            main = next((i for i in items if i[:3] == item[:3]), None)
            if changed and main:
                items.remove(main)
                entry = e if _claim(e) else main.entry
                item = item._replace(lines=main.lines + e.lines, entry=entry)
            items.append(item)
        nothing = any(_NONE.search(x.text) for x in lines)
        after = parts[index + 1][1] if index + 1 < len(parts) else None
        end = after[0].block if after else section.end_block
        start = lines[0].block if lines else section.end_block
        if (entries or nothing) and start == end == (lines[-1].block):
            complete.add(gu)
        eulgu_empty |= gu == "eulgu" and nothing and not entries
    return _Summary(items, owners, complete, eulgu_empty)


def _check(rights: list[_Right], summary: _Summary) -> None:
    """식별, 상태, 채권최고액을 대조하고 요약에만 있는 권리를 더한다."""
    matched: dict[int, _Item] = {}
    unmatched = []
    for item in summary.items:
        same = [
            r
            for r in rights
            if (r.gu, r.rank, r.kind) == (item.gu, item.rank, item.kind)
        ]
        twins = sum(
            (other.gu, other.rank, other.kind) == (item.gu, item.rank, item.kind)
            for other in summary.items
        )
        if len(same) == 1 and twins == 1:
            matched[id(same[0])] = item
        else:
            unmatched.append(item)
    doubtful: set[int] = set()
    added = []
    for item in unmatched:
        candidates = [
            r
            for r in rights
            if r.gu == item.gu
            and id(r) not in matched
            and (item.rank == "?" or r.rank == item.rank)
            and (item.rank != "?" or item.kind in (None, r.kind))
        ]
        for right in candidates:
            doubtful.add(id(right))
            right.unknown(item.lines)
        known = any(r.gu == item.gu and r.rank == item.rank for r in rights)
        readable = item.rank != "?" and item.kind not in (None, "own")
        if readable and not candidates and not known:
            added.append(item)
    for right in rights:
        if item := matched.get(id(right)):
            if right.status == RightStatus.CANCELLED:
                right.unknown(item.lines)
            amount = _claim(item.entry)
            if amount and right.amount and amount[0].value != right.amount[0].value:
                right.conflict = [right.amount[0].lines, amount[0].lines]
        elif (
            id(right) not in doubtful
            and right.status == RightStatus.ACTIVE
            and right.gu in summary.complete
            and right.kind not in _UNLISTED
        ):
            right.unknown()
    for item in added:
        kind = item.kind
        if item.gu == "gapgu" and kind in ("근저당권", "저당권"):
            kind = "기타"
        rights.append(
            _Right(
                item.gu,
                item.rank,
                kind,
                [item.lines],
                RightStatus.UNKNOWN,
                sure=False,
                amount=_claim(item.entry),
            )
        )
