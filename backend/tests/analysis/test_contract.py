import builtins
import gc
import logging
import socket
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import pymupdf
import pytest
from pydantic import BaseModel, ValidationError

from backend.analysis.contract import structure_contract
from backend.analysis.schemas import (
    ContractExtraction,
    ContractFields,
    ContractParty,
    Field,
    LandlordIdentifier,
    SpecialTerm,
)
from backend.document.schemas import ExtractedDocument, PageText
from backend.document.service import extract_document
from backend.tests.analysis.contract_samples import (
    realtor_form_pages,
    standard_form_pages,
)


def make_document(*texts: str) -> ExtractedDocument:
    """텍스트마다 한 페이지인 가상 문서를 만든다."""
    return ExtractedDocument(
        pages=[
            PageText(page_number=number, text=text, method="text", readable=True)
            for number, text in enumerate(texts, start=1)
        ]
    )


def fields_of(*texts: str) -> ContractFields:
    """가상 문서를 구조화한 화면용 결과를 돌려준다."""
    return structure_contract(make_document(*texts)).fields


def assert_missing(field: Field) -> None:
    """항목을 찾지 못한 상태인지 확인한다."""
    assert (field.value, field.source_text, field.confidence) == (None, None, "low")
    assert field.confirmed is False


def test_anl01_ac20_unrelated_text_gives_empty_fields() -> None:
    """계약서가 아니면 예외 없이 모든 항목을 비워서 반환한다."""
    # when
    result = structure_contract(make_document("오늘의 날씨는 맑음입니다.\n점심 메뉴"))

    # then
    assert isinstance(result, ContractExtraction)
    fields = result.fields
    for name in (
        "property_address",
        "deposit",
        "monthly_rent",
        "start_date",
        "end_date",
        "contract_date",
        "special_terms",
    ):
        assert_missing(getattr(fields, name))
    for parties, party_id in (
        (fields.landlords, "landlord-1"),
        (fields.tenants, "tenant-1"),
    ):
        assert [party.party_id for party in parties] == [party_id]
        assert_missing(parties[0].name)
        assert_missing(parties[0].address)
    assert fields.agents == []
    assert fields.unreadable_pages == []


def test_anl01_ac3_label_value_within_two_lines() -> None:
    """값은 다음 줄에서도 찾지만 다른 라벨이 먼저 나오면 멈춘다."""
    # when
    spaced = fields_of("보 증 금\n금 50,000,000원")
    blocked = fields_of("보증금\n차임 500,000원")

    # then
    assert spaced.deposit.value == 50_000_000
    assert spaced.deposit.confidence == "high"
    assert blocked.deposit.value is None
    assert blocked.monthly_rent.value == 500_000


@pytest.mark.parametrize(
    "text",
    ["₩120,000,000", "일억이천만원정", "1억 2,000만원", "12,000만원"],
)
def test_anl01_ac8_amount_notations(text: str) -> None:
    """여러 금액 표기를 원 단위 정수로 바꾼다."""
    # when
    fields = fields_of(f"보증금: {text}")

    # then
    assert fields.deposit.value == 120_000_000


def test_anl01_ac8_monthly_rent_none_and_blank() -> None:
    """월세가 '없음'이면 0, 비어 있으면 None이다."""
    # when
    none = fields_of("월세: 없음")
    blank = fields_of("차임(월세)  금        원정은 매월   일에 지급한다")

    # then
    assert none.monthly_rent.value == 0
    assert blank.monthly_rent.value is None


def test_anl01_ac9_amount_conflict_is_blank() -> None:
    """표기가 서로 다른 금액이면 비우고 원문을 남긴다."""
    # when
    conflict = fields_of("보증금 금 일억원정(₩120,000,000)")
    same = fields_of("보증금 금 일억원정(₩100,000,000)")

    # then
    assert conflict.deposit.value is None
    assert conflict.deposit.confidence == "low"
    assert "일억원정" in conflict.deposit.source_text
    assert "₩120,000,000" in conflict.deposit.source_text
    assert same.deposit.value == 100_000_000


def test_anl01_ac4_special_terms_are_not_contract_values() -> None:
    """특약에 적힌 금액은 계약 조건으로 보지 않는다."""
    # when
    fields = fields_of(
        "보증금 금 50,000,000원\n[특약사항]\n- 보증금: 1,000만원을 먼저 반환"
    )

    # then
    assert fields.deposit.value == 50_000_000


def test_anl01_ac12_terms_split_by_marker() -> None:
    """번호나 기호로 특약을 나누고 이어지는 줄은 앞 특약에 붙인다."""
    # when
    fields = fields_of(
        "특약사항\n1. 반려동물을 키우지 않는다.\n2) 연체 이자는\n1.5배로 한다.\n"
        "③ 도배는 임대인이 한다.\n- 주차 1대\n"
        "본 계약을 증명하기 위하여 서명한다."
    )

    # then
    terms = fields.special_terms.value
    assert [term.number for term in terms] == [1, 2, 3, 4]
    assert [term.text for term in terms] == [
        "반려동물을 키우지 않는다.",
        "연체 이자는 1.5배로 한다.",
        "도배는 임대인이 한다.",
        "주차 1대",
    ]
    assert fields.special_terms.confidence == "high"


def test_anl01_ac13_terms_none_empty_and_unmarked() -> None:
    """기호 없는 특약, '없음', 특약란 없음을 구분한다."""
    # when
    unmarked = fields_of("특약사항\n도배는 임대인이 한다.\n주차는 1대로 한다.")
    empty = fields_of("특약사항\n없음")
    missing = fields_of("보증금 1억원")

    # then
    assert [term.text for term in unmarked.special_terms.value] == [
        "도배는 임대인이 한다. 주차는 1대로 한다."
    ]
    assert unmarked.special_terms.confidence == "low"
    assert empty.special_terms.value == []
    assert_missing(missing.special_terms)


def test_anl01_ac5_leased_part_is_appended_once() -> None:
    """임차할 부분의 호수는 소재지에 없을 때만 붙인다."""
    # given
    address = "서울특별시 강남구 가상로 12"

    # when
    added = fields_of(f"소재지: {address}\n임차할 부분: 202호 전체")
    kept = fields_of(f"소재지: {address} 202호\n임차할 부분: 202호 전체")

    # then
    assert added.property_address.value == f"{address} 202호"
    assert kept.property_address.value == f"{address} 202호"


@pytest.mark.parametrize(
    "text",
    [
        "임대차기간은 2026년 1월 2일부터 2028.1.1까지로 한다.",
        "2026-01-02까지 인도하고, 임대차기간은 인도일로부터\n2028년 1월 1일까지로 한다.",
    ],
)
def test_anl01_ac10_period_notations(text: str) -> None:
    """두 가지 기간 표기에서 시작일과 종료일을 찾는다."""
    # when
    fields = fields_of(text)

    # then
    assert fields.start_date.value == date(2026, 1, 2)
    assert fields.end_date.value == date(2028, 1, 1)
    assert fields.start_date.confidence == "high"


def test_anl01_ac11_invalid_or_reversed_dates() -> None:
    """없는 날짜는 비우고, 순서가 뒤집힌 기간은 low로 둔다."""
    # when
    invalid = fields_of("2026년 1월 2일부터 2028년 2월 30일까지")
    reversed_ = fields_of("2026년 1월 2일부터 2025년 1월 1일까지")

    # then
    assert invalid.end_date.value is None
    assert "2028년 2월 30일" in invalid.end_date.source_text
    assert reversed_.start_date.value == date(2026, 1, 2)
    assert reversed_.end_date.value == date(2025, 1, 1)
    assert reversed_.start_date.confidence == "low"
    assert reversed_.end_date.confidence == "low"


def test_anl01_ac10_contract_date() -> None:
    """계약일은 라벨이나 증명 문구 뒤의 날짜에서 찾는다."""
    # when
    labeled = fields_of("계약일: 2025.12.20")
    closing = fields_of(
        "특약사항\n- 2025.1.1 점검 완료\n본 계약을 증명하기 위하여 보관한다.\n"
        "2025년 12월 20일\n임대인 성명"
    )

    # then
    assert labeled.contract_date.value == date(2025, 12, 20)
    assert closing.contract_date.value == date(2025, 12, 20)


def values_of(parties: list) -> list[tuple[str | None, str | None]]:
    """당사자마다의 이름과 주소를 모은다."""
    return [(party.name.value, party.address.value) for party in parties]


def test_anl01_ac6_parties_in_order() -> None:
    """여러 당사자를 적힌 순서대로 담고 이름과 주소를 짝짓는다."""
    # when
    fields = fields_of(
        "임대인 성명 홍 길 동 (인)\n주소 서울시 강남구 가상로 1\n"
        "성명 이영희\n주소 서울시 강남구 가상로 2\n"
        "대리인 성명 박대리\n주소 서울시 강남구 가상로 3\n"
        "임차인 성명 김임차 서명 또는 날인 인\n주소\n서울시 강남구 가상로 4\n"
        "대리인 성명\n주소"
    )

    # then
    assert values_of(fields.landlords) == [
        ("홍길동", "서울시 강남구 가상로 1"),
        ("이영희", "서울시 강남구 가상로 2"),
    ]
    assert values_of(fields.tenants) == [("김임차", "서울시 강남구 가상로 4")]
    assert values_of(fields.agents) == [("박대리", "서울시 강남구 가상로 3")]
    assert [p.party_id for p in fields.landlords + fields.agents] == [
        "landlord-1",
        "landlord-2",
        "agent-1",
    ]
    assert fields.landlords[0].name.confidence == "high"


def test_anl01_ac7_header_and_signature_names() -> None:
    """머리말 이름과 서명란 이름이 다르면 충돌이고, 서명란이 비면 머리말을 쓴다."""
    # given
    header = "임대인(홍길동)과 임차인(김임차)은 계약을 체결한다."

    # when
    same = fields_of(f"{header}\n임대인 성명 홍 길 동")
    differs = fields_of(f"{header}\n임대인 성명 김철수")
    blank = fields_of(f"{header}\n임대인 성명")

    # then
    assert same.landlords[0].name.value == "홍길동"
    name = differs.landlords[0].name
    assert (name.value, name.confidence) == (None, "low")
    assert "홍길동" in name.source_text and "김철수" in name.source_text
    assert blank.landlords[0].name.value == "홍길동"
    assert blank.tenants[0].name.value == "김임차"


def signature(role: str, name: str, number: str | None = None) -> str:
    """가상의 서명란 한 사람분을 만든다."""
    lines = [f"{role} 성명 {name}", "주소 서울시 강남구 가상로 1"]
    if number is not None:
        lines.append(f"주민등록번호 {number}")
    return "\n".join(lines)


def fronts_of(*texts: str) -> dict[str, str | None]:
    """임대인마다의 주민등록번호 앞 6자리를 모은다."""
    result = structure_contract(make_document(*texts))
    return {
        item.party_id: item.resident_number_front
        for item in result.landlord_identifiers
    }


def test_anl01_ac15_landlord_front_numbers() -> None:
    """임대인마다 앞 6자리를 담고 확실하지 않으면 비운다."""
    # when
    fronts = fronts_of(
        "\n".join(
            [
                signature("임대인", "홍길동", "900101-1234567"),
                signature("임대인", "이영희", "910202-*******"),
                signature("임차인", "김임차", "920303-1234567"),
            ]
        )
    )

    # then
    assert fronts == {"landlord-1": "900101", "landlord-2": "910202"}


@pytest.mark.parametrize(
    "number",
    [None, "991399-1234567", "900101-1234567 / 910202-1234567"],
)
def test_anl01_ac15_unclear_number_is_blank(number: str | None) -> None:
    """번호가 없거나 날짜가 아니거나 두 개면 None이다."""
    # when
    fronts = fronts_of(signature("임대인", "홍길동", number))

    # then
    assert fronts == {"landlord-1": None}


def test_anl01_ac16_front_number_is_hidden() -> None:
    """앞 6자리와 뒷자리는 출력과 오류 메시지에 나오지 않는다."""
    # given
    document = make_document(signature("임대인", "홍길동", "900101-1234567"))

    # when
    result = structure_contract(document)
    with pytest.raises(ValidationError) as error:
        LandlordIdentifier(party_id=1, resident_number_front=9001011234567)
    dumped = [
        repr(result),
        str(result.model_dump()),
        result.model_dump_json(),
        str(error.value),
    ]

    # then
    for text in dumped:
        assert "900101" not in text
        assert "1234567" not in text
    assert result.landlord_identifiers[0].resident_number_front == "900101"
    assert "1234567" not in str([vars(i) for i in result.landlord_identifiers])
    assert "1234567" not in str(vars(result.fields))
    assert "resident_number" not in str(ContractFields.model_json_schema())


def test_anl01_ac24_party_id_links_identifier() -> None:
    """party_id로 임대인과 비교용 정보를 연결한다."""
    # when
    result = structure_contract(
        make_document(
            "\n".join(
                [
                    signature("임대인", "홍길동", "900101-1234567"),
                    signature("임대인", "이영희", "910202-1234567"),
                ]
            )
        )
    )

    # then
    landlords = result.fields.landlords
    ids = [party.party_id for party in landlords]
    assert len(set(ids)) == len(ids) == 2
    for item in result.landlord_identifiers:
        assert ids.count(item.party_id) == 1
    landlords.reverse()
    landlords.pop()
    assert landlords[0].party_id == "landlord-2"


@pytest.mark.parametrize(
    "numbers",
    [
        ("900101-1234567", "910202-1234567"),
        (None, None),
        ("900101-*******", "900101-*******"),
        ("900101-1234567", "900101-2234567"),
    ],
)
def test_anl01_ac22_same_name_is_not_merged(numbers: tuple) -> None:
    """번호 13자리가 같지 않으면 이름이 같아도 따로 두고 low로 둔다."""
    # given
    text = "\n".join(signature("임대인", "홍길동", number) for number in numbers)

    # when
    result = structure_contract(make_document(text))

    # then
    names = [party.name for party in result.fields.landlords]
    assert [(n.value, n.confidence) for n in names] == [("홍길동", "low")] * 2
    assert [i.resident_number_front for i in result.landlord_identifiers] == [
        number and number[:6] for number in numbers
    ]


def test_anl01_ac23_same_number_is_merged_and_unclear_owner_is_blank() -> None:
    """이름과 번호가 같으면 합치고, 번호의 주인이 불확실하면 비운다."""
    # given
    one = signature("임대인", "홍길동", "900101-1234567")
    moved = one.replace("가상로 1", "가상로 9")

    # when
    merged = structure_contract(make_document(f"{one}\n{one}"))
    conflict = structure_contract(make_document(f"{one}\n{moved}"))
    uneven = structure_contract(
        make_document(f"{one}\n{signature('임대인', '이영희')}")
    )

    # then
    assert len(merged.fields.landlords) == 1
    assert merged.fields.landlords[0].name.confidence == "high"
    assert merged.landlord_identifiers[0].resident_number_front == "900101"
    address = conflict.fields.landlords[0].address
    assert (address.value, address.confidence) == (None, "low")
    assert [i.resident_number_front for i in uneven.landlord_identifiers] == [
        None,
        None,
    ]
    assert [p.address.confidence for p in uneven.fields.landlords] == ["low"] * 2


PII = (
    "900101-1234567",
    "1990년 1월 1일",
    "010-1234-5678",
    "test.user@example.com",
    "123-456-789012",
)


def all_strings(value: object) -> list[str]:
    """중첩된 모델과 목록까지 모든 문자열을 모은다."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, BaseModel):
        value = [getattr(value, name) for name in type(value).model_fields]
    if isinstance(value, list):
        return [text for item in value for text in all_strings(item)]
    return []


def test_anl01_ac17_no_pii_in_any_string() -> None:
    """화면용 결과의 어떤 문자열에도 개인정보가 남지 않는다."""
    # given
    number, birth, phone, email, account = PII
    pii = f"{number} 생년월일: {birth} {phone} {email} 국민은행 {account}"
    text = "\n".join(
        [
            f"소재지: 서울시 강남구 가상로 12 {pii}",
            f"보증금 금 100,000,000원 {pii}",
            f"2026년 1월 2일부터 2028년 1월 1일까지 {pii}",
            f"계약일: 2025년 12월 20일 {pii}",
            "특약사항",
            f"- 연락 {pii}",
            f"임대인 성명 홍길동 {pii}",
            f"주소 서울시 강남구 가상로 1 {pii}",
        ]
    )

    # when
    fields = fields_of(text)

    # then
    strings = all_strings(fields)
    for value in PII:
        assert not any(value in text for text in strings)
        assert value not in fields.model_dump_json()
    assert fields.landlords[0].name.value == "홍길동"
    assert fields.landlords[0].address.value == "서울시 강남구 가상로 1"
    assert fields.property_address.value == "서울시 강남구 가상로 12"


def test_anl01_ac21_masking_keeps_context() -> None:
    """단서와 함께 있거나 줄이 나뉜 번호를 가리고 계약 조건은 남긴다."""
    # when
    fields = fields_of(
        "계약일: 2025년 12월 20일\n보증금 금 100,000,000원\n특약사항\n"
        "- 임차인 생년월일: 1990년 1월 1일\n"
        "- 국민은행 계좌 123-456-789012 로 지급\n"
        "- 연락처 010-1234\n-5678"
    )

    # then
    texts = [term.text for term in fields.special_terms.value]
    assert "[생년월일]" in texts[0]
    assert "[계좌번호]" in texts[1]
    assert "[전화번호]" in texts[2]
    joined = " ".join(all_strings(fields))
    for value in ("1990년", "789012", "5678"):
        assert value not in joined
    assert fields.contract_date.value == date(2025, 12, 20)
    assert fields.deposit.value == 100_000_000


def pages_of(*pages: tuple[str | None, str]) -> ExtractedDocument:
    """(글, 추출 방식) 목록으로 문서를 만든다. 글이 None이면 읽지 못한 페이지다."""
    return ExtractedDocument(
        pages=[
            PageText(
                page_number=number,
                text=text or "",
                method=method,
                readable=text is not None,
            )
            for number, (text, method) in enumerate(pages, 1)
        ]
    )


def test_anl01_ac14_unreadable_pages_are_reported() -> None:
    """읽지 못한 페이지를 알리고 OCR에서 찾은 값은 low로 둔다."""
    # given
    partial = pages_of(
        ("보증금 1억원", "text"),
        (None, "ocr"),
        ("2026년 1월 2일부터 2028년 1월 1일까지", "ocr"),
    )

    # when
    fields = structure_contract(partial).fields
    complete = structure_contract(pages_of(("보증금 1억원", "text"))).fields
    nothing = structure_contract(pages_of((None, "ocr"), (None, "ocr"))).fields

    # then
    assert fields.deposit.confidence == "high"
    assert fields.start_date.value == date(2026, 1, 2)
    assert fields.start_date.confidence == "low"
    assert fields.unreadable_pages == [2]
    assert complete.unreadable_pages == []
    assert nothing.unreadable_pages == [1, 2]
    assert_missing(nothing.deposit)
    assert_missing(nothing.special_terms)
    assert_missing(nothing.landlords[0].name)


def test_anl01_ac27_lines_do_not_cross_unreadable_page() -> None:
    """읽지 못한 페이지를 건너뛰어 줄을 잇지 않는다."""
    # when
    split = structure_contract(
        pages_of(
            ("특약사항\n도배는 임대인이 한다.", "text"),
            (None, "ocr"),
            ("주차는 1대로 한다.", "text"),
        )
    ).fields
    title_only = structure_contract(
        pages_of(("특약사항", "text"), (None, "ocr"))
    ).fields
    stated_none = structure_contract(
        pages_of(("특약사항\n없음", "text"), (None, "ocr"))
    ).fields
    amount = structure_contract(
        pages_of(("보증금", "text"), (None, "ocr"), ("금 100,000,000원", "text"))
    ).fields

    # then
    assert [t.text for t in split.special_terms.value] == [
        "도배는 임대인이 한다.",
        "주차는 1대로 한다.",
    ]
    assert split.special_terms.confidence == "low"
    assert title_only.special_terms.value is None
    assert stated_none.special_terms.value == []
    assert stated_none.special_terms.confidence == "low"
    assert amount.deposit.value is None


def test_anl01_ac29_appendix_and_previous_contract_are_ignored() -> None:
    """이전 계약 칸과 별지의 값은 추출하지 않는다."""
    # when
    fields = fields_of(
        "보증금 금 100,000,000원\n"
        "갱신 전 임대차계약 기간 및 금액\n"
        "계약 기간 2022.1.2 부터 2024.1.1 까지\n"
        "보증금: 50,000,000원, 차임: 월 300,000원\n"
        "임대인 성명 홍길동",
        "별지1)\n보증금 6천만원 또는 월차임 30만원\n임대인 (성명) 김철수",
    )

    # then
    assert fields.deposit.value == 100_000_000
    assert fields.monthly_rent.value is None
    assert fields.start_date.value is None
    assert fields.end_date.value is None
    assert [p.name.value for p in fields.landlords] == ["홍길동"]


def test_anl01_ac30_form_layout_noise_is_skipped() -> None:
    """세로 라벨, 중개사 칸, 안내 문구, 쪽번호를 처리한다."""
    # when
    fields = fields_of(
        "소재지\n(도로명주소)\n서울시 강남구 가상로 12\n"
        "특약사항\n- 도배는 임대인이\n- 2 / 4 -\n한다.\n"
        "본 계약을 증명하기 위하여 서명한다.\n"
        "임\n대\n인\n주소 서울시 강남구 가상로 1\n성명 홍길동 서명 또는 날인 인\n"
        "대리인 주소\n성명\n"
        "개업공인중개사\n사무소소재지 서울시 강남구 가상로 99\n대표 성명 박중개"
    )

    # then
    assert values_of(fields.landlords) == [("홍길동", "서울시 강남구 가상로 1")]
    assert fields.agents == []
    strings = " ".join(all_strings(fields))
    for noise in ("가상로 99", "박중개", "도로명주소", "2 / 4"):
        assert noise not in strings
    assert fields.property_address.value == "서울시 강남구 가상로 12"
    assert [t.text for t in fields.special_terms.value] == ["도배는 임대인이 한다."]


def make_pdf(pages: list[list[str]]) -> bytes:
    """줄마다 한 줄씩 적은 텍스트 PDF를 만든다."""
    with pymupdf.open() as pdf:
        for lines in pages:
            page = pdf.new_page()
            for number, line in enumerate(lines):
                page.insert_text(
                    (40, 30 + number * 18), line, fontname="korea", fontsize=9
                )
        return pdf.tobytes()


def assert_full_contract(fields: ContractFields) -> None:
    """두 양식에 채운 값이 모두 확실하게 추출됐는지 확인한다."""
    expected = {
        "property_address": "서울특별시 강남구 가상로 12 202호",
        "deposit": 100_000_000,
        "monthly_rent": 500_000,
        "start_date": date(2026, 1, 2),
        "end_date": date(2028, 1, 1),
        "contract_date": date(2025, 12, 20),
    }
    for name, value in expected.items():
        field = getattr(fields, name)
        assert (name, field.value, field.confidence) == (name, value, "high")
        assert field.confirmed is False
    assert values_of(fields.landlords) == [("홍길동", "서울특별시 서초구 가상대로 34")]
    assert values_of(fields.tenants) == [("김임차", "서울특별시 마포구 가상길 56")]
    for party in fields.landlords + fields.tenants:
        assert party.name.confidence == party.address.confidence == "high"
    assert fields.agents == []
    assert [term.text for term in fields.special_terms.value] == [
        "반려동물을 키우지 않는다.",
        "도배와 장판은 임대인이 새로 한다.",
    ]
    assert fields.special_terms.confidence == "high"
    assert fields.unreadable_pages == []


def test_anl01_ac1_standard_form_pdf() -> None:
    """표준계약서 형식의 텍스트 PDF에서 모든 항목을 추출한다."""
    # given
    document = extract_document([make_pdf(standard_form_pages())])

    # when
    result = structure_contract(document)

    # then
    assert_full_contract(result.fields)
    assert result.landlord_identifiers[0].resident_number_front == "800101"


def test_anl01_ac2_realtor_form() -> None:
    """공인중개사 양식에서 모든 항목을 추출한다."""
    # given
    document = make_document(*("\n".join(page) for page in realtor_form_pages()))

    # when
    result = structure_contract(document)

    # then
    assert_full_contract(result.fields)
    assert result.landlord_identifiers[0].resident_number_front == "800101"


LONG_TEXT_SCRIPT = """
import sys
import tempfile
import time

from backend.analysis.contract import structure_contract
from backend.document.schemas import ExtractedDocument, PageText

prefix, unit = sys.argv[1], sys.argv[2]
text = prefix + (unit * (20000 // len(unit) + 1))[:20000]
page = PageText(page_number=1, text=text, method="text", readable=True)
started = time.perf_counter()
structure_contract(ExtractedDocument(pages=[page]))
assert time.perf_counter() - started < 10
"""


@pytest.mark.parametrize(
    ("prefix", "unit"),
    [
        ("", "임대인 성명 "),
        ("", "보 증 금 "),
        ("", "일억이천만"),
        ("", "1. "),
        ("", "1 "),
        ("", "9"),
        ("", "2026.1.2 "),
        ("", "900101-"),
        ("", " "),
        ("", "\n"),
        ("특약사항\n", "1. "),
    ],
)
def test_anl01_ac25_long_repeated_text_finishes(prefix: str, unit: str) -> None:
    """반복된 긴 입력도 마스킹을 포함해 10초 안에 끝난다."""
    # when
    # 정규식은 중간에 멈출 수 없어 별도 프로세스에 시간 제한을 둔다.
    result = subprocess.run(
        [sys.executable, "-c", LONG_TEXT_SCRIPT, prefix, unit],
        cwd=Path(__file__).parents[3],
        capture_output=True,
        check=False,
        timeout=30,
    )

    # then
    assert result.returncode == 0, result.stderr.decode(errors="replace")


@pytest.mark.parametrize("suffix", ["원", ""])
def test_anl01_ac26_oversized_values_are_rejected(suffix: str) -> None:
    """상한을 넘는 금액, 이름, 주소는 비우고 원문은 200자까지만 담는다."""
    # when
    fields = fields_of(
        f"\x00\n보증금 {'9' * 5000}{suffix}\n임대인 성명 {'가' * 21}\n주소 {'나' * 201}"
    )

    # then
    landlord = fields.landlords[0]
    for field in (fields.deposit, landlord.name, landlord.address):
        assert (field.value, field.confidence) == (None, "low")
        assert 0 < len(field.source_text) <= 200


def test_anl01_ac26_full_width_amount() -> None:
    """NUL 문자가 섞여도 전각 숫자 보증금을 정수로 바꾼다."""
    # when
    fields = fields_of("\x00\n보증금 １００,０００,０００원\x00")

    # then
    assert fields.deposit.value == 100_000_000


SENSITIVE_TEXT = """\
소재지: 서울시 강남구 가상로 12
보증금 금 123,456,789원
특약사항
- 연락 010-1234-5678 test.user@example.com 국민은행 123-456-789012
임대인 성명 홍길동
주소 서울시 서초구 가상대로 34
주민등록번호 900101-1234567 생년월일: 1990년 1월 1일"""


def test_anl01_ac18_nothing_is_logged_or_saved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """문서의 값을 로그, 콘솔, 파일에 남기지 않는다."""
    # given
    written = []
    real_open = builtins.open

    def spy_open(file, mode="r", *args, **kwargs):
        """쓰기로 연 파일을 기록한다."""
        if set(mode) & set("wax+"):
            written.append(file)
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(builtins, "open", spy_open)
    caplog.set_level(logging.DEBUG)

    # when
    structure_contract(make_document(SENSITIVE_TEXT))
    structure_contract(
        make_document(SENSITIVE_TEXT.replace("123,456,789원", "9" * 50 + "원"))
    )

    # then
    output = capsys.readouterr()
    assert caplog.text == output.out == output.err == ""
    assert written == []
    assert list(tmp_path.iterdir()) == []


def test_anl01_ac19_works_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """네트워크 연결을 막아도 정상 동작한다."""

    def refuse(*args: object, **kwargs: object) -> None:
        """네트워크를 쓰면 실패시킨다."""
        raise AssertionError("네트워크를 사용했습니다.")

    # given
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)

    # when
    fields = fields_of(SENSITIVE_TEXT)

    # then
    assert fields.deposit.value == 123_456_789


def test_anl01_ac28_identifier_is_not_retained() -> None:
    """결과의 참조를 없애면 비교용 정보가 남지 않는다."""
    # given
    result = structure_contract(make_document(SENSITIVE_TEXT))
    assert result.landlord_identifiers[0].resident_number_front == "900101"

    # when
    del result
    gc.collect()
    remaining = [o for o in gc.get_objects() if type(o) is LandlordIdentifier]
    following = structure_contract(make_document(signature("임대인", "이영희")))

    # then
    assert remaining == []
    assert following.landlord_identifiers[0].resident_number_front is None


@pytest.mark.parametrize(
    "model",
    [Field[int], ContractParty, SpecialTerm, ContractFields, ContractExtraction],
)
def test_anl01_ac16_validation_errors_hide_input(model: type[BaseModel]) -> None:
    """어느 모델이든 검증 오류 메시지에 입력값을 넣지 않는다."""
    # when
    with pytest.raises(ValidationError) as error:
        model.model_validate("900101-1234567")

    # then
    assert "900101" not in str(error.value)


def test_anl01_ac15_number_without_name_is_kept() -> None:
    """서명란에 번호만 있어도 머리말 이름의 임대인에게 앞 6자리를 담는다."""
    # when
    result = structure_contract(
        make_document(
            "임대인(홍길동)과 임차인(김임차)은 계약한다.\n"
            "임대인 주민등록번호 900101-1234567"
        )
    )

    # then
    assert result.fields.landlords[0].name.value == "홍길동"
    assert result.landlord_identifiers[0].resident_number_front == "900101"


@pytest.mark.parametrize(
    ("text", "name", "original"),
    [
        ("보증금: 협의", "deposit", "협의"),
        ("보 증 금 금 협의", "deposit", "협의"),
        ("보증금\n협의", "deposit", "협의"),
        ("월세: 추후 결정", "monthly_rent", "추후 결정"),
    ],
)
def test_anl01_ac31_unconvertible_amount_is_format_error(
    text: str, name: str, original: str
) -> None:
    """금액으로 바꿀 수 없는 값은 비우고 원문을 남긴다."""
    # when
    field = getattr(fields_of(text), name)

    # then
    assert (field.value, field.confidence) == (None, "low")
    assert original in field.source_text


@pytest.mark.parametrize(
    "text",
    [
        "협의",
        "보증금:",
        "보증금 금        원정 (₩          )",
        "차임(월세)  금        원정은 매월   일에 지급한다",
        "보증금 반환은 계약 종료 후에 한다.",
        "보증금: 임차인에게 계약 종료 후 반환한다.",
        "보증금 반환과 관련하여 임차인은",
    ],
)
def test_anl01_ac31_blank_or_clause_is_not_found(text: str) -> None:
    """빈 칸과 조항 문장은 찾지 못한 것으로 둔다."""
    # when
    fields = fields_of(text)

    # then
    assert_missing(fields.deposit)
    assert_missing(fields.monthly_rent)


def test_anl01_ac31_found_amount_wins_over_unconvertible_text() -> None:
    """다른 곳에서 금액을 찾으면 바꿀 수 없는 글은 충돌로 보지 않는다."""
    # when
    fields = fields_of("보증금: 협의\n보증금: 1억원")

    # then
    assert fields.deposit.value == 100_000_000
