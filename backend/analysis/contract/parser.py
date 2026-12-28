"""문서를 줄과 구역으로 나누고 전체 분석 흐름과 특약 추출을 맡는다."""

import re
from typing import NamedTuple

from backend.analysis.common import (
    _GAP,
    _RESIDENT_MARK,
    _field,
    _Found,
    _join,
    _Line,
    _spaced,
    _without_masks,
)
from backend.analysis.contract.fields import (
    _CONTRACT_DATE,
    _DEPOSIT,
    _RENT,
    _is_wrong_amount,
    _labeled,
    _periods,
    _property_addresses,
)
from backend.analysis.contract.parties import _parties
from backend.analysis.schemas import (
    ContractExtraction,
    ContractFields,
    Field,
    SpecialTerm,
)
from backend.analysis.values import _amounts, _dates
from backend.document.masking import mask_for_review
from backend.document.schemas import ExtractedDocument, MaskedDocument

_SPECIAL_TITLE = re.compile(rf"^[^가-힣\n]{{0,10}}{_spaced('특약사항')}(?![가-힣])")


_PROOF = re.compile(_spaced("계약을 증명하기 위하여"))


_SIGNATURE = re.compile(
    rf"^[^가-힣\n]{{0,10}}{_spaced('임대인')}"
    rf"{_GAP}(?:$|[:：\]]|{_spaced('성명')}|{_spaced('주소')}|{_spaced('주민')})"
)


_TERM_MARKER = re.compile(
    r"^[^\S\n]{0,20}(?:\d{1,2}\.(?!\d)|\d{1,2}\)|[①-⑳]|[-•](?!\d{3}))[^\S\n]{0,10}"
)


_NO_TERMS = re.compile(rf"(?:(?:{_spaced('해당')}){_GAP})?{_spaced('없음')}{_GAP}\.?")


# 별지 제목부터 문서 끝까지는 계약 내용이 아니다.
_APPENDIX = re.compile(
    rf"^[^\w\n]{{0,10}}별{_GAP}지{_GAP}"
    rf"(?:\d{{1,2}}{_GAP}\)(?![에의을를와과은는])|\d{{0,2}}[^\w\n]{{0,5}}$)"
)


_PREVIOUS = re.compile(
    rf"^[^가-힣\n]{{0,10}}{_spaced('갱신 전 임대차계약')}(?![과와의에을를은는])"
)


# 이전 계약 칸 안에 이어지는 줄
_PREVIOUS_ROW = re.compile(
    rf"^[^가-힣\d\n]{{0,10}}(?:\d{{4}}|(?:{_spaced('계약')}{_GAP})?{_spaced('기간')}"
    rf"|{_spaced('보증금')}|{_spaced('차임')}|{_spaced('월세')}|{_spaced('금액')})"
)


# 값이 아닌 인쇄된 안내 문구와 쪽번호
_NOISE = re.compile(
    rf"\({_GAP}{_spaced('도로명주소')}{_GAP}\)"
    rf"|\(?{_spaced('상세주소가 있는 경우')}[^()\n]{{0,30}}?{_spaced('기재')}{_GAP}\)?"
    rf"|{_spaced('서명 또는 날인')}(?:{_GAP}\(?인\)?(?![가-힣]))?"
    r"|^\s{0,10}-\s{0,3}\d{1,3}\s{0,3}/\s{0,3}\d{1,3}\s{0,3}-\s{0,10}$"
)


_VERTICAL_WORDS = ("임대인", "임차인", "대리인", "개업공인중개사")


_BROKER = re.compile(
    rf"{_spaced('개업공인중개사')}|{_spaced('사무소')}{_GAP}"
    rf"(?:{_spaced('소재지')}|{_spaced('명칭')})"
)


class _Sections(NamedTuple):
    """계약서를 나눈 구역. 특약란 제목이 없으면 special은 None이다."""

    body: list[_Line]
    special: list[_Line] | None
    closing: list[_Line]
    signature: list[_Line]
    # 특약란 안이나 바로 뒤에 읽지 못한 페이지가 있는지
    cut: bool


def structure_contract(document: ExtractedDocument) -> ContractExtraction:
    """계약서 1건에서 계약 조건을 추출한다."""
    # 마스킹은 긴 글에서 느리므로 한 번만 한다.
    masked = mask_for_review(document)
    unreadable = [p.page_number for p in document.pages if not p.readable]
    sections = _split(_lines(document, masked), len(unreadable))
    # 특약에 적힌 금액과 날짜는 계약 조건이 아니다.
    lines = sections.body + sections.closing + sections.signature
    parties, identifiers = _parties(sections.body, sections.signature, document, masked)
    start_dates, end_dates = _periods(sections.body)
    start, end = _field(start_dates), _field(end_dates)
    if start.value and end.value and end.value <= start.value:
        start.confidence = end.confidence = "low"
    contract_dates = _labeled(lines, _CONTRACT_DATE, _dates)
    contract_dates += [
        _Found(value, (line,))
        for line in sections.closing
        for value in _dates(line.text)
    ]
    return ContractExtraction(
        fields=ContractFields(
            property_address=_without_masks(_field(_property_addresses(sections.body))),
            landlords=parties["landlord"],
            tenants=parties["tenant"],
            agents=parties["agent"],
            deposit=_field(_labeled(lines, _DEPOSIT, _amounts, _is_wrong_amount)),
            monthly_rent=_field(_labeled(lines, _RENT, _amounts, _is_wrong_amount)),
            start_date=start,
            end_date=end,
            contract_date=_field(contract_dates),
            special_terms=_special_terms(sections.special, sections.cut),
            unreadable_pages=unreadable,
        ),
        landlord_identifiers=identifiers,
    )


def _lines(document: ExtractedDocument, masked: MaskedDocument) -> list[_Line]:
    """먼저 마스킹한 문서를 줄 목록으로 바꾼다."""
    lines = []
    block = 0
    for page, masked_page in zip(document.pages, masked.pages, strict=True):
        if not page.readable:
            block += 1
            continue
        count = 0
        for raw in masked_page.text.splitlines():
            text = _NOISE.sub("", raw)
            if text.strip():
                lines.append(_Line(text, page.page_number, page.method, count, block))
            count += raw.count(_RESIDENT_MARK)
    lines = _join_vertical(lines)
    for index, line in enumerate(lines):
        if _APPENDIX.match(line.text):
            return lines[:index]
    return lines


def _join_vertical(lines: list[_Line]) -> list[_Line]:
    """한 글자씩 나뉜 세로 라벨을 한 줄로 합친다."""
    joined: list[_Line] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        for word in _VERTICAL_WORDS:
            chunk = lines[index : index + len(word)]
            if [part.text.strip() for part in chunk] == list(word):
                line = line._replace(text=word)
                index += len(word) - 1
                break
        joined.append(line)
        index += 1
    return joined


def _split(lines: list[_Line], total_blocks: int) -> _Sections:
    """본문, 특약란, 계약 증명 문구, 서명란으로 나눈다."""
    body: list[_Line] = []
    special: list[_Line] | None = None
    closing: list[_Line] = []
    signature: list[_Line] = []
    current = body
    title_block = 0
    last_block = None  # 특약란 다음 첫 줄의 block
    previous = broker = False
    for line in lines:
        if current is body and (title := _SPECIAL_TITLE.match(line.text)):
            current = special = []
            title_block = line.block
            # 제목과 같은 줄에 적은 내용도 특약이다.
            rest = line.text[title.end() :].lstrip(" \t]):：】")
            if rest:
                current.append(line._replace(text=rest))
            previous = False
            continue
        if current is not special:
            if _PREVIOUS.match(line.text):
                previous = True
                continue
            if previous and _PREVIOUS_ROW.match(line.text):
                continue
        previous = False
        # 서명란은 개업공인중개사 칸 앞에서 끝난다.
        broker = broker or (current is signature and bool(_BROKER.search(line.text)))
        if broker:
            continue
        if current is not signature and _SIGNATURE.match(line.text):
            current = signature
        elif current in (body, special) and _PROOF.search(line.text):
            current = closing
        if special is not None and current not in (body, special):
            last_block = line.block if last_block is None else last_block
        current.append(line)
    # 특약란 뒤에 줄이 없으면 문서 끝까지를 본다.
    end_block = total_blocks if last_block is None else last_block
    cut = special is not None and end_block != title_block
    return _Sections(body, special, closing, signature, cut)


def _special_terms(lines: list[_Line] | None, cut: bool) -> Field[list[SpecialTerm]]:
    """특약란을 번호나 기호에 따라 나눈다."""
    if lines is None:
        return Field()
    terms: list[list[str]] = []
    marked = False
    block = None
    for line in lines:
        marker = _TERM_MARKER.match(line.text)
        text = line.text[marker.end() if marker else 0 :].strip()
        if marker or not terms or line.block != block:
            terms.append([text])
        else:
            terms[-1].append(text)
        marked = marked or marker is not None
        block = line.block
    texts = [_join(list(filter(None, parts)), " ") for parts in terms]
    texts = [text for text in texts if text and not _NO_TERMS.fullmatch(text)]
    stated_none = any(_NO_TERMS.fullmatch(" ".join(parts)) for parts in terms)
    # 읽지 못한 페이지에 특약이 있을 수 있으면 '특약 없음'으로 보지 않는다.
    if cut and not texts and not stated_none:
        return Field()
    sure = (
        not cut
        and (marked or not texts)
        and all(line.method == "text" for line in lines)
    )
    return Field(
        value=[SpecialTerm(number=n, text=text) for n, text in enumerate(texts, 1)],
        source_text=_join([line.text.strip() for line in lines], "\n") or None,
        confidence="high" if sure else "low",
    )
