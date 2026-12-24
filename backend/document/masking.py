"""개인정보 탐지와 마스킹. 원문과 탐지 값은 어디에도 남기지 않는다."""

import re
from datetime import datetime
from typing import NamedTuple

from backend.core.exceptions import MaskingFailedException
from backend.document.schemas import (
    ExtractedDocument,
    MaskedDocument,
    MaskedPage,
    PiiDetection,
)

_LABELS = {
    "resident_number": "[주민등록번호]",
    "birth_date": "[생년월일]",
    "phone": "[전화번호]",
    "email": "[이메일]",
    "account": "[계좌번호]",
    "name": "[이름]",
    "address": "[주소]",
    "number": "[번호]",
}
# 검토용에서 가리는 종류. 나머지는 외부 전송용에서만 가린다.
_REVIEW_KINDS = {"resident_number", "birth_date", "phone", "email", "account"}

# 글자 수가 변하지 않는 1:1 변환이라 탐지 위치가 원문과 같다.
_NORMALIZE = str.maketrans("０１２３４５６７８９‐‑‒–—―−－＊＋", "0123456789--------*+")

_SEP = r"(?:-|[^\S\n])?"
_RESIDENT = re.compile(
    rf"(?<![\d-])(?P<birth>\d{{6}})(?P<sep>{_SEP})[\d*]{{7}}(?![\d*-])"
)
_PHONE = re.compile(
    rf"(?<![\d+-])(?:\+82{_SEP}0?|0)(?:1[016789]|2|[3-6][1-5]|70|50\d?)"
    rf"{_SEP}\d{{3,4}}{_SEP}\d{{4}}(?![\d-])"
)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_DATE = (
    r"(?<!\d)(?:(?:\d{4}|\d{2})"
    r"(?:\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일"
    r"|(?P<dsep>[.\-/])[^\S\n]?\d{1,2}(?P=dsep)[^\S\n]?\d{1,2}\.?)"
    r"|\d{8}|\d{6})(?!\d)"
)
_BIRTH = (
    re.compile(rf"생년월일\s*[:：]?\s*(?P<value>{_DATE})"),
    re.compile(rf"(?P<value>{_DATE})(?=생)"),
)
# 하이픈으로만 이어진 번호를 먼저 보고, 그다음 공백 구분까지 본다.
_NUMBERS = (
    re.compile(r"\d(?:-?\d)*"),
    re.compile(rf"\d(?:{_SEP}\d)*"),
)
_ACCOUNT_CLUE = re.compile(
    r"은행|농협|수협|축협|신협|새마을금고|우체국|증권|뱅크|계좌|입금|송금|예금주"
)
_AMOUNT_NUMBER = re.compile(r"(?<![\d-])\d+(?:,\d{3})*(?![\d-])")
_AMOUNT_PREFIX = re.compile(r"(?:[₩￦]|(?<![가-힣])금)\s*$")
_AMOUNT_UNIT = re.compile(r"\s*(?:원|천\s*원|만|억)")
_AMOUNT_LABEL = re.compile(
    r"(?:보증금|전세금|계약금|중도금|잔금|차임|월세|관리비|매매대금|채권최고액)"
    r"\s*[:：]?\s*$"
)
_WRITTEN_DATE = re.compile(
    r"(?<!\d)\d{4}(?:\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일"
    r"|(?P<dsep>[.\-/])[^\S\n]?\d{1,2}(?P=dsep)[^\S\n]?\d{1,2})(?!\d)"
)


_NAME_LABELS = (
    re.compile(r"(?:성명|이름)(?:\s*[:：]\s*|[^\S\n]+)(?P<value>[가-힣]{2,4})"),
    re.compile(
        r"(?:임대인|임차인|소유자|공유자|대리인|채무자|채권자|중개인|보증인)"
        r"\s*[:：]\s*(?P<value>[가-힣]{2,4})"
    ),
)
# 도로명·동·리 + 번호
_STREET = (
    r"[가-힣][가-힣\d·.]*?(?:로|길|동|리)\s*(?:산\s*)?\d+(?:-\d+)?(?!\d)"
    r"(?:번지|\s*번?길\s*\d+(?:-\d+)?)?"
)
_SIDO = (
    r"(?:서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충청[남북]|충[남북]"
    r"|전라[남북]|전[남북]|경상[남북]|경[남북]|제주)"
    r"(?:특별자치시|특별자치도|특별시|광역시|도|시)?"
)
_ADDRESS = re.compile(
    # '부동산의 표시'의 '표시'는 시 이름이 아니다.
    rf"(?<![가-힣])(?!표시)(?:{_SIDO}|[가-힣]{{1,4}}[시군구])"
    rf"(?:\s*[가-힣\d·]+?[시군구읍면])*\s*{_STREET}"
    # 뒤따르는 건물 이름과 동·층·호
    r"(?:\s*,?\s*(?:[가-힣A-Za-z]+(?:아파트|빌라|타운|오피스텔|빌딩)\s*)?"
    r"(?:제?\s*[A-Za-z]?\d+|[A-Za-z가나다라](?=동))\s*(?:동|층|호))*"
)
_ADDRESS_LABEL = re.compile(
    r"(?:주소|소재지)[^\S\n]*[:：][^\S\n]*(?P<value>[^\x00\n\s][^\x00\n]*)"
)


# 앞 그룹은 거주지가 아닌 라벨이다. '도로명주소'가 '주소'보다 먼저 맞아야 한다.
_RESIDENCE_LABEL = re.compile(
    r"(?P<property>소재지|도로명주소|부동산의\s*표시)"
    r"|주소|거주지|임대인|임차인|소유자|공유자|대리인|채무자"
)


class _Span(NamedTuple):
    """탐지한 종류와 원문 위치."""

    kind: str
    start: int
    end: int


def mask_for_review(document: ExtractedDocument) -> MaskedDocument:
    """화면 검토용으로 마스킹한다. 대조에 필요한 이름과 주소는 남긴다."""
    pages: list[MaskedPage] = []
    detections: list[PiiDetection] = []
    for page in document.pages:
        spans = [s for s in _find_spans(page.text) if s.kind in _REVIEW_KINDS]
        text, found = _replace(page.text, spans)
        # 치환한 뒤의 텍스트에서 찾아야 위치가 결과와 맞는다.
        found = sorted(found + _find_residences(text), key=lambda s: s.start)
        pages.append(
            MaskedPage(page_number=page.page_number, text=text, readable=page.readable)
        )
        detections += [
            PiiDetection(
                kind=span.kind,
                page_number=page.page_number,
                start=span.start,
                end=span.end,
            )
            for span in found
        ]
    return MaskedDocument(pages=pages, detections=detections)


def mask_for_external(text: str, names: list[str], addresses: list[str]) -> str:
    """외부 LLM에 보낼 특약 텍스트를 마스킹한다."""
    missing = [
        label
        for label, values in (("이름", names), ("주소", addresses))
        if not _valid_values(values)
    ]
    if missing:
        raise MaskingFailedException(
            f"{'과 '.join(missing)} 정보가 없어 외부 AI 점검을 할 수 없습니다. "
            "검토 화면에서 입력한 뒤 다시 시도해 주세요."
        )
    masked = _replace(text, _find_spans(text, names, addresses))[0]
    _verify(masked, names, addresses)
    return masked


def _verify(masked: str, names: list[str], addresses: list[str]) -> None:
    """마스킹한 텍스트를 다시 검사해 개인정보가 남았으면 차단한다."""
    for label in _LABELS.values():
        masked = masked.replace(label, "\x00" * len(label))
    remaining = _without_overlap(masked, _find_spans(masked, names, addresses))
    # 줄바꿈으로 나뉜 번호와 이메일을 찾는다. 이름과 주소 목록은 원래 줄바꿈을 무시한다.
    joined = masked.replace("\r", "").replace("\n", "")
    remaining += [
        span
        for span in _find_spans(joined)
        if span.kind in {"resident_number", "phone", "email"}
    ]
    if remaining:
        kinds = dict.fromkeys(_LABELS[span.kind].strip("[]") for span in remaining)
        raise MaskingFailedException(
            f"특약에 가리지 못한 개인정보({', '.join(kinds)})가 있어 "
            "외부 AI 점검을 할 수 없습니다. 검토 화면에서 수정한 뒤 다시 시도해 주세요."
        )


def _valid_values(values: list[str]) -> list[str]:
    """공백을 뺀 2자 이상인 값만 남긴다."""
    return [value for value in values if len("".join(value.split())) >= 2]


def _find_spans(
    text: str, names: list[str] | None = None, addresses: list[str] | None = None
) -> list[_Span]:
    """적용 순서대로 개인정보의 위치를 찾는다."""
    text = text.translate(_NORMALIZE)
    spans = [_Span("email", *m.span()) for m in _EMAIL.finditer(text)]
    spans += [
        _Span("resident_number", *m.span())
        for m in _RESIDENT.finditer(text)
        if m["sep"] or _is_date(m["birth"])
    ]
    spans += [
        _Span("birth_date", *m.span("value"))
        for pattern in _BIRTH
        for m in pattern.finditer(text)
    ]
    spans += [_Span("phone", *m.span()) for m in _PHONE.finditer(_blank(text, spans))]
    scan = _blank(text, spans)
    scan = _blank(scan, _find_excluded(scan))
    accounts = _find_accounts(scan)
    spans += accounts + _find_unknown_numbers(_blank(scan, accounts))
    return spans + _find_names(text, names) + _find_addresses(text, addresses)


def _find_names(text: str, names: list[str] | None) -> list[_Span]:
    """목록의 이름(긴 것부터)과 라벨 뒤의 이름을 찾는다."""
    values = sorted(
        _valid_values(names or []), key=lambda v: len("".join(v.split())), reverse=True
    )
    spans = [
        _Span("name", *m.span())
        for value in values
        for m in _loose(value).finditer(text)
    ]
    return spans + [
        _Span("name", *m.span("value"))
        for pattern in _NAME_LABELS
        for m in pattern.finditer(text)
    ]


def _find_addresses(text: str, addresses: list[str] | None) -> list[_Span]:
    """목록의 주소와 그 '도로명 + 번호', 주소 형식, 라벨 뒤의 주소를 찾는다."""
    values = _valid_values(addresses or [])
    values += [
        street
        for value in values
        for street in re.findall(_STREET, value.translate(_NORMALIZE))
    ]
    spans = [m.span() for value in values for m in _loose(value).finditer(text)]
    spans += [m.span() for m in _ADDRESS.finditer(text)]
    spans += [m.span("value") for m in _ADDRESS_LABEL.finditer(text)]
    return _merge(spans)


def _loose(value: str) -> re.Pattern[str]:
    """글자 사이의 공백을 무시하고 값을 찾는 패턴을 만든다."""
    chars = "".join(value.translate(_NORMALIZE).split())
    pattern = r"\s*".join(map(re.escape, chars))
    # 번호로 끝나면 더 긴 번호의 앞부분은 찾지 않는다.
    return re.compile(pattern + (r"(?!\d)" if chars[-1].isdigit() else ""))


def _merge(spans: list[tuple[int, int]]) -> list[_Span]:
    """겹치는 주소 위치를 하나로 합친다."""
    merged: list[_Span] = []
    for start, end in sorted(spans):
        if merged and start < merged[-1].end:
            merged[-1] = _Span("address", merged[-1].start, max(merged[-1].end, end))
        else:
            merged.append(_Span("address", start, end))
    return merged


def _is_date(yymmdd: str) -> bool:
    """6자리가 날짜로 유효한지 확인한다."""
    try:
        datetime.strptime(yymmdd, "%y%m%d")
    except ValueError:
        return False
    return True


def _find_residences(text: str) -> list[_Span]:
    """가장 가까운 라벨이 사람을 가리키는 주소를 찾는다."""
    spans = []
    for match in _ADDRESS.finditer(text.translate(_NORMALIZE)):
        lines = text[: match.start()].split("\n")[-3:]
        labels = list(_RESIDENCE_LABEL.finditer("\n".join(lines)))
        if labels and not labels[-1]["property"]:
            spans.append(_Span("residence_address", *match.span()))
    return spans


def _find_excluded(text: str) -> list[_Span]:
    """계좌번호나 알 수 없는 번호로 보지 않을 금액과 날짜를 찾는다."""
    spans = [_Span("date", *m.span()) for m in _WRITTEN_DATE.finditer(text)]
    for match in _AMOUNT_NUMBER.finditer(text):
        line = _line_of(text, match.start())
        before = text[: match.start()]
        if (
            "," in match.group()
            or _AMOUNT_PREFIX.search(before)
            or _AMOUNT_UNIT.match(text, match.end())
            or (_AMOUNT_LABEL.search(before) and not _ACCOUNT_CLUE.search(line))
        ):
            spans.append(_Span("amount", *match.span()))
    return spans


def _find_accounts(text: str) -> list[_Span]:
    """금융 단서가 있는 줄의 10~14자리 번호를 찾는다."""
    return [
        _Span("account", *match.span())
        for pattern in _NUMBERS
        for match in pattern.finditer(text)
        if 10 <= _digit_count(match.group()) <= 14
        and _ACCOUNT_CLUE.search(_line_of(text, match.start()))
    ]


def _find_unknown_numbers(text: str) -> list[_Span]:
    """앞 규칙에 해당하지 않는 10자리 이상 번호를 찾는다."""
    return [
        _Span("number", *match.span())
        for pattern in _NUMBERS
        for match in pattern.finditer(text)
        if _digit_count(match.group()) >= 10
    ]


def _digit_count(number: str) -> int:
    """구분자를 뺀 자릿수를 센다."""
    return sum(char.isdigit() for char in number)


def _line_of(text: str, position: int) -> str:
    """position이 있는 줄을 돌려준다."""
    start = text.rfind("\n", 0, position) + 1
    end = text.find("\n", position)
    return text[start : end if end >= 0 else len(text)]


def _blank(text: str, spans: list[_Span]) -> str:
    """이미 찾은 부분을 글자 수를 유지한 채 지운다."""
    chars = list(text)
    for span in spans:
        chars[span.start : span.end] = "\x00" * (span.end - span.start)
    return "".join(chars)


def _without_overlap(text: str, spans: list[_Span]) -> list[_Span]:
    """먼저 찾은 것을 남기고, 뒤의 탐지는 겹치지 않는 부분만 남긴다."""
    taken: list[_Span] = []
    for span in spans:
        pieces = [(span.start, span.end)]
        for other in taken:
            pieces = [
                piece
                for start, end in pieces
                for piece in (
                    (start, min(end, other.start)),
                    (max(start, other.end), end),
                )
                if piece[0] < piece[1]
            ]
        taken += [
            _Span(span.kind, start, end)
            for start, end in pieces
            if any(char.isalnum() or char == "*" for char in text[start:end])
        ]
    return sorted(taken, key=lambda s: s.start)


def _replace(text: str, spans: list[_Span]) -> tuple[str, list[_Span]]:
    """치환 문구로 바꾸고, 바꾼 텍스트 기준의 위치를 함께 돌려준다."""
    parts: list[str] = []
    found: list[_Span] = []
    last = 0
    length = 0
    for span in _without_overlap(text, spans):
        label = _LABELS[span.kind]
        parts += [text[last : span.start], label]
        length += span.start - last
        found.append(_Span(span.kind, length, length + len(label)))
        length += len(label)
        last = span.end
    parts.append(text[last:])
    return "".join(parts), found
