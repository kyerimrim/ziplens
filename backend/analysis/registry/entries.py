"""구역을 등기 단위로 나누고 등기목적(대상 번호, 종류, 동작)을 해석한다."""

import re
from typing import NamedTuple

from backend.analysis.common import _join, _Line

# 등기목적이 시작하는 모양
_PURPOSE_START = (
    r"(?:[\d?]{1,3}(?:-\d{1,3}){0,2}번|갑구|을구|소유|공유|합유|근저당|저당|전세|임차|주택임차"
    r"|지상|지역|가압류|압류|가처분|가등기|임의경매|강제경매|경매|신탁|질권|환매|금지|등기명의)"
)
_OLD = r"\([^\S\n]{0,3}전[^\S\n]{0,3}\d{1,3}(?:-\d{1,3})?[^\S\n]{0,3}\)"
_OLD_NUMBER = re.compile(rf"[\s|]{{0,20}}{_OLD}[\s|]{{0,20}}")
_HEAD = re.compile(
    r"^[\s|]{0,20}(\d{1,3}(?:-\d{1,3}){0,2})(?![\d\-.,/:번년월일동층호])"
    rf"[\s|]{{0,10}}(?:{_OLD})?"
    r"[\s|]{0,10}"
)
_SUMMARY_HEAD = re.compile(
    rf"^[\s|]{{0,20}}(?:(\d{{1,3}}(?:-\d{{1,3}}){{0,2}}|\?)[\s|]{{1,10}})?"
    rf"(?={_PURPOSE_START})"
)
_PURPOSE = re.compile(_PURPOSE_START)
# 접수일 앞까지가 등기목적이다.
_PURPOSE_END = re.compile(r"\||\d{4}[^\S\n]{0,3}[년.\-]|[^\S\n]{2,}(?=제\d)")
# 한 칸에 번호 없이 적는 두 번째 등기목적
_EXTRA = re.compile(
    r"^[\s|]{0,20}(신탁|소유권이전|소유권일부이전|소유권보존)"
    r"(?=[^\S\n]{0,10}(?:$|\||\d{4}[년.\-]|신탁원부))"
)
_TARGETS = re.compile(r"(?<![\d\-])(\d{1,3}(?:-\d{1,3}){0,2})번")
_ENDINGS = ("말소", "회복", "변경", "경정", "이전")

_RANK_MAIN = re.compile(r"\d+")


class _Entry(NamedTuple):
    """등기 하나. purpose는 공백을 없앤 등기목적이다."""

    rank: str
    purpose: str
    lines: tuple[_Line, ...]
    action: str
    kind: str | None
    targets: tuple[str, ...]

    @property
    def main(self) -> int | None:
        match = _RANK_MAIN.match(self.rank)
        return int(match.group()) if match else None

    @property
    def text(self) -> str:
        return _join([line.text.strip() for line in self.lines], "\n")


def _kind(purpose: str) -> str | None:
    """등기목적이 가리키는 권리의 종류. 소유권은 'own'이다."""
    # 다른 권리를 목적으로 하는 권리
    if re.search(
        r"(?:근저당권|저당권|전세권|임차권|지상권)[^,]{0,30}?"
        r"(?:압류|가처분|근저당|저당|전세권|가등기|질권)",
        purpose,
    ):
        return "기타"
    for kind, words in (
        ("가등기", ("가등기",)),
        ("경매개시결정", ("경매개시결정",)),
        ("가압류", ("가압류",)),
        ("가처분", ("가처분",)),
        ("압류", ("압류",)),
        ("근저당권", ("근저당",)),
        ("저당권", ("저당",)),
        ("전세권", ("전세권",)),
        ("임차권", ("임차권",)),
        ("신탁", ("신탁",)),
        ("own", ("소유권", "소유자", "지분")),
    ):
        if any(word in purpose for word in words):
            return kind
    return None


def _classify(purpose: str) -> tuple[str, str | None, tuple[str, ...]]:
    """등기목적을 동작, 종류, 대상 번호로 나눈다."""
    targets = tuple(_TARGETS.findall(purpose))
    pointed = bool(re.match(r"(?:갑구|을구)?[\d?]", purpose))
    # 대상 번호와 끝의 동작을 뺀 것이 대상의 종류다.
    rest = re.sub(r"(?:(?:\d|\?|-){1,12}번,?|갑구|을구)", "", purpose)
    rest = re.sub(
        r"(?:(?:설정)?(?:등기)?(?:의)?(?:일부)?말소(?:회복)?(?:등기)?)$", "", rest
    )
    change = "변경" in purpose or "경정" in purpose
    if purpose.endswith(("말소회복", "말소회복등기")) or "말소회복" in purpose:
        return "restore", _kind(rest), targets
    if purpose.endswith(("말소", "말소등기")):
        kind = "change" if "변경" in rest or "경정" in rest else _kind(rest)
        return "cancel", kind, targets
    if "등기명의인" in purpose:
        return "rename", "change", targets
    if change:
        kind = _kind(purpose)
        return ("rename" if kind == "own" else "change"), "change", targets
    kind = _kind(purpose)
    if kind == "own" and purpose.endswith(("이전", "보존", "소유자")):
        return "own", "own", targets
    if pointed and kind not in (None, "own") and purpose.endswith("이전"):
        return "transfer", "change", targets
    if kind and kind != "own":
        complete = re.search(
            r"(?:설정|압류|가처분|가등기|결정|신탁|임차권|전세권)$", purpose
        )
        if not pointed or kind == "기타" or complete or "지분" in purpose:
            return "right", kind, targets
    if pointed:
        return "unclear", None, targets
    return "right", "기타", targets


def _purpose_of(lines: list[_Line], index: int, start: int) -> str | None:
    """index 줄의 start부터, 없으면 다음 줄에서 등기목적을 읽는다."""
    rest = lines[index].text[start:]
    # '(전 2)'만 있는 줄은 건너뛴다.
    follows = index + 1 < len(lines) and _OLD_NUMBER.fullmatch(lines[index + 1].text)
    if follows and not rest.strip(" \t|"):
        index += 1
        rest = ""
    if not rest.strip(" \t|"):
        index += 1
        if index >= len(lines) or lines[index].block != lines[index - 1].block:
            return None
        rest = lines[index].text.lstrip(" \t|")
    if not _PURPOSE.match(rest):
        return None
    end = _PURPOSE_END.search(rest)
    purpose = "".join(rest[: end.start() if end else 200].split())[:60]
    # 칸이 좁아 나뉜 'N번…말소'는 다음 줄과 잇는다.
    if (
        "번" in purpose
        and not end
        and not purpose.endswith(_ENDINGS)
        and index + 1 < len(lines)
    ):
        joined = purpose + "".join(lines[index + 1].text.split())[:30]
        if joined.endswith(("말소", "회복", "변경", "경정")):
            return joined
    return purpose


def _entries(lines: list[_Line]) -> list[_Entry]:
    """순위번호가 나오는 곳마다 나눈다. 읽지 못한 페이지를 넘어 잇지 않는다."""
    heads = []
    for index, line in enumerate(lines):
        match = _HEAD.match(line.text)
        if match and (purpose := _purpose_of(lines, index, match.end())):
            heads.append((index, match.group(1), purpose))
    entries = []
    for number, (index, rank, purpose) in enumerate(heads):
        end = heads[number + 1][0] if number + 1 < len(heads) else len(lines)
        group = tuple(x for x in lines[index:end] if x.block == lines[index].block)
        purposes = [purpose]
        if not purpose.endswith(("말소", "회복")):
            for line in group[1:]:
                extra = _EXTRA.match(line.text)
                if extra and extra.group(1) not in purposes:
                    purposes.append(extra.group(1))
        entries += [_Entry(rank, p, group, *_classify(p)) for p in purposes]
    return entries


def _summary_entries(lines: list[_Line]) -> list[_Entry]:
    """요약의 줄을 항목으로 나눈다. 번호를 읽지 못하면 rank는 '?'다."""
    heads = []
    for index, line in enumerate(lines):
        if match := _SUMMARY_HEAD.match(line.text):
            if purpose := _purpose_of(lines, index, match.end()):
                heads.append((index, match.group(1) or "?", purpose))
        elif match := _HEAD.match(line.text):
            if purpose := _purpose_of(lines, index, match.end()):
                heads.append((index, match.group(1), purpose))
            elif re.match(r"[^\d\s]", line.text[match.end() :]):
                heads.append((index, match.group(1), ""))
    # 번호만 있는 줄 다음의 등기목적 줄은 같은 항목이다.
    heads = [
        head
        for n, head in enumerate(heads)
        if not (
            n
            and head[1] == "?"
            and heads[n - 1][0] == head[0] - 1
            and lines[heads[n - 1][0]].text.strip(" |").isdigit()
        )
    ]
    entries = []
    for number, (index, rank, purpose) in enumerate(heads):
        end = heads[number + 1][0] if number + 1 < len(heads) else len(lines)
        group = tuple(x for x in lines[index:end] if x.block == lines[index].block)
        kind = _classify(purpose)[1] if purpose else None
        if "변경" in purpose or "경정" in purpose:
            kind = _kind(purpose)
            rank = rank.split("-")[0]
        entries.append(_Entry(rank, purpose, group, "right", kind, ()))
    return entries
