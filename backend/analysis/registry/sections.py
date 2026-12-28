"""마스킹한 문서를 줄로 바꾸고 반복 문구를 뺀 뒤 구역으로 나눈다."""

import re
from typing import NamedTuple

from backend.analysis.common import _GAP, _RESIDENT_MARK, _Line, _spaced
from backend.document.schemas import ExtractedDocument, MaskedDocument

_LEAD = r"^[^\w\n【\[]{0,10}"


def _title(word: str) -> re.Pattern[str]:
    """'【 갑 구 】' 모양의 구역 제목."""
    return re.compile(rf"{_LEAD}[【\[]{_GAP}{_spaced(word)}{_GAP}[】\]]")


_TITLES = {
    "title": _title("표제부"),
    "gapgu": _title("갑구"),
    "eulgu": _title("을구"),
    "summary": re.compile(
        rf"{_LEAD}[【\[]?{_GAP}{_spaced('주요 등기사항 요약')}(?![은는을를이가])"
    ),
    # 읽지 않는 구역
    "skip": re.compile(
        rf"{_LEAD}(?:[【\[]{_GAP})?(?:{_spaced('공동담보목록')}|{_spaced('매매목록')})"
        rf"{_GAP}(?:[】\]]|$)"
    ),
}

_DISPLAY = re.compile(
    rf"^\s{{0,20}}\[{_GAP}(?:{_spaced('집합건물')}|{_spaced('건물')}){_GAP}\]"
)
_DATE_LABEL = re.compile(
    "|".join(map(_spaced, ("열람일시", "열람일", "발급일", "발행일")))
)

# 등기 내용이 아닌 줄
_NOISE = re.compile(
    rf"^\s{{0,10}}{_spaced('고유번호')}"
    r"|^\s{0,10}-?\s{0,3}\d{1,3}\s{0,3}/\s{0,3}\d{1,3}\s{0,3}-?\s{0,10}$"
    rf"|^\s{{0,10}}[*※]|{_spaced('본 등기사항')}|{_spaced('실선으로 그어진')}"
    rf"|{_spaced('관할등기소')}|{_spaced('이 하 여 백')}|{_spaced('출력일시')}"
    rf"|{_spaced('발행등기소')}|{_spaced('등기사항전부증명서')}"
    rf"|{_spaced('등기사항일부증명서')}|^\s{{0,10}}\[{_GAP}(?:참{_GAP}고|주{_GAP}의)"
)

_HEADER_WORDS = re.compile(
    "|".join(
        map(
            _spaced,
            (
                "등기원인 및 기타사항",
                "권리자 및 기타사항",
                "소재지번",
                "건물명칭 및 번호",
                "건물내역",
                "순위번호",
                "표시번호",
                "등기목적",
                "등기원인",
                "접수정보",
                "접수",
                "주요등기사항",
                "대상소유자",
                "등기명의인",
                "주민",
                "등록번호",
                "최종지분",
                "소유지분",
                "주소",
            ),
        )
    )
)


class _Section(NamedTuple):
    """구역 하나의 줄. cut은 구역 안이나 바로 뒤에 읽지 못한 페이지가 있는지다."""

    lines: list[_Line]
    start_block: int
    end_block: int

    @property
    def cut(self) -> bool:
        return self.end_block != self.start_block


class _Document(NamedTuple):
    """구역으로 나눈 등기부. 제목이 없는 구역은 None이다."""

    title: _Section | None
    gapgu: _Section | None
    eulgu: _Section | None
    summary: _Section | None
    displays: list[_Line]
    dates: list[_Line]
    with_cancelled: bool


def _lines(document: ExtractedDocument, masked: MaskedDocument) -> list[_Line]:
    """먼저 마스킹한 문서를 줄 목록으로 바꾼다."""
    lines = []
    block = 0
    for page, masked_page in zip(document.pages, masked.pages, strict=True):
        if not page.readable:
            block += 1
            continue
        count = 0
        for text in masked_page.text.splitlines():
            if text.strip():
                lines.append(_Line(text, page.page_number, page.method, count, block))
            count += text.count(_RESIDENT_MARK)
    return lines


def _is_header(text: str) -> bool:
    """표 머리글만 있는 줄인지 본다."""
    rest, count = _HEADER_WORDS.subn("", text)
    return count > 0 and not rest.strip(" \t|()·,")


def _split(lines: list[_Line], total_blocks: int) -> _Document:
    """표제부, 갑구, 을구, 요약으로 나누고 반복 문구를 뺀다."""
    found: dict[str, list[_Line]] = {}
    starts: dict[str, int] = {}
    ends: dict[str, int] = {}
    displays: list[_Line] = []
    dates: list[_Line] = []
    with_cancelled = False
    current = None
    for line in lines:
        text = line.text
        name = next((n for n, p in _TITLES.items() if p.match(text)), None)
        # 요약 안의 '[ 갑구 ]' 같은 말은 새 구역이 아니다.
        if current == "summary" and name != "summary":
            name = None
        if name:
            if current and current != name:
                ends[current] = line.block
            current = name
            found.setdefault(name, [])
            starts.setdefault(name, line.block)
            # 표제부는 '전유부분' 표시를 쓰므로 제목 줄을 남긴다.
            if name == "title":
                found[name].append(line)
            elif name in ("gapgu", "eulgu"):
                rest = _TITLES[name].sub("", text, count=1)
                rest = re.sub(r"^\s{0,10}\([^()\n]{0,60}\)", "", rest)
                if rest.strip():
                    found[name].append(line._replace(text=rest))
            continue
        with_cancelled = with_cancelled or "말소사항" in text.replace(" ", "")
        if _DATE_LABEL.search(text):
            dates.append(line)
            continue
        if _DISPLAY.match(text):
            displays.append(line)
            continue
        if _NOISE.search(text) or _is_header(text):
            continue
        if current:
            found[current].append(line)
    if current:
        ends[current] = total_blocks
    sections = {
        name: _Section(found[name], starts[name], ends.get(name, total_blocks))
        for name in found
    }
    return _Document(
        *(sections.get(name) for name in ("title", "gapgu", "eulgu", "summary")),
        displays,
        dates,
        with_cancelled,
    )
