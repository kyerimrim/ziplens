import builtins
import logging
import socket
import tempfile
from pathlib import Path

import pytest

from backend.core.exceptions import MaskingFailedException
from backend.document.masking import mask_for_external, mask_for_review
from backend.document.schemas import ExtractedDocument, MaskedDocument, PageText

CLEAR_PII_TEXT = (
    "임차인 주민등록번호 900101-1234567 입니다.\n"
    "생년월일: 1990년 1월 1일\n"
    "연락처 010-1234-5678, 메일 test.user@example.com\n"
    "국민은행 123-456-789012 예금주 확인"
)


def make_document(*texts: str) -> ExtractedDocument:
    """텍스트마다 한 페이지인 가상 문서를 만든다."""
    return ExtractedDocument(
        pages=[
            PageText(page_number=number, text=text, method="text", readable=True)
            for number, text in enumerate(texts, start=1)
        ]
    )


def review_text(text: str) -> str:
    """한 페이지짜리 문서를 검토용으로 마스킹한 텍스트를 돌려준다."""
    return mask_for_review(make_document(text)).pages[0].text


def external_text(
    text: str,
    names: tuple[str, ...] = ("홍길동",),
    addresses: tuple[str, ...] = ("서울특별시 강남구 가상로 12, 101동 202호",),
) -> str:
    """가상의 이름과 주소로 외부 전송용 마스킹을 한다."""
    return mask_for_external(text, list(names), list(addresses))


def test_doc02_ac1_review_masks_clear_pii() -> None:
    """형식이 분명한 개인정보 다섯 가지만 치환 문구로 바꾼다."""
    # when
    masked = review_text(CLEAR_PII_TEXT)

    # then
    assert masked == (
        "임차인 주민등록번호 [주민등록번호] 입니다.\n"
        "생년월일: [생년월일]\n"
        "연락처 [전화번호], 메일 [이메일]\n"
        "국민은행 [계좌번호] 예금주 확인"
    )


def test_doc02_ac2_detections_point_to_replacements() -> None:
    """탐지 위치는 치환 문구를 가리키고 원문 값을 담지 않는다."""
    # given
    document = make_document("표지", CLEAR_PII_TEXT)

    # when
    result: MaskedDocument = mask_for_review(document)

    # then
    assert [
        (d.kind, d.page_number, result.pages[d.page_number - 1].text[d.start : d.end])
        for d in result.detections
    ] == [
        ("resident_number", 2, "[주민등록번호]"),
        ("birth_date", 2, "[생년월일]"),
        ("phone", 2, "[전화번호]"),
        ("email", 2, "[이메일]"),
        ("account", 2, "[계좌번호]"),
    ]
    assert set(result.detections[0].model_dump()) == {
        "kind",
        "page_number",
        "start",
        "end",
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("010-1234-5678", "[전화번호]"),
        ("010 1234 5678", "[전화번호]"),
        ("01012345678", "[전화번호]"),
        ("０１０－１２３４－５６７８", "[전화번호]"),
        ("010–1234–5678", "[전화번호]"),
        ("+82 10-1234-5678", "[전화번호]"),
        ("02-123-4567", "[전화번호]"),
        ("031-123-4567", "[전화번호]"),
        ("070-1234-5678", "[전화번호]"),
        ("0504-123-4567", "[전화번호]"),
        ("900101-1234567", "[주민등록번호]"),
        ("900101 1234567", "[주민등록번호]"),
        ("9001011234567", "[주민등록번호]"),
        ("９００１０１－１２３４５６７", "[주민등록번호]"),
        ("900101-*******", "[주민등록번호]"),
        ("900101-1******", "[주민등록번호]"),
        ("900101-1234567 010-1234-5678", "[주민등록번호] [전화번호]"),
        ("9913991234567", "9913991234567"),
        ("12-010-1234-5678", "12-010-1234-5678"),
        ("010-1234-56789", "010-1234-56789"),
    ],
)
def test_doc02_ac3_number_formats_are_masked(text: str, expected: str) -> None:
    """번호의 여러 표기를 가리고, 더 긴 번호의 일부는 떼지 않는다."""
    # when
    masked = review_text(text)

    # then
    assert masked == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "계약일 2026년 12월 24일, 1990년 1월 1일생",
            "계약일 2026년 12월 24일, [생년월일]생",
        ),
        ("생년월일 1990.01.01.", "생년월일 [생년월일]"),
        ("생년월일: 1990-01-01", "생년월일: [생년월일]"),
        ("생년월일 900101", "생년월일 [생년월일]"),
        ("900101생", "[생년월일]생"),
    ],
)
def test_doc02_ac4_only_birth_date_is_masked(text: str, expected: str) -> None:
    """라벨이나 '생'이 붙은 날짜만 생년월일로 가린다."""
    # when
    masked = review_text(text)

    # then
    assert masked == expected


@pytest.mark.parametrize(
    "text",
    [
        "보증금 1000000000",
        "금 1,000,000,000원",
        "1000000000원을 국민은행 계좌로 입금",
        "₩1000000000",
        "채권최고액: 1000000000",
        "1000000000만원",
    ],
)
def test_doc02_ac5_amounts_are_kept(text: str) -> None:
    """금액은 두 용도 모두 가리지 않는다."""
    # when
    masked = (review_text(text), external_text(text))

    # then
    assert masked == (text, text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("계약금 계좌 123456789012", "계약금 계좌 [계좌번호]"),
        ("국민은행 계약금 123456789012", "국민은행 계약금 [계좌번호]"),
        (
            "국민은행 123-456-789012 100만원 2026-12-24",
            "국민은행 [계좌번호] 100만원 2026-12-24",
        ),
    ],
)
def test_doc02_ac6_account_clue_beats_amount_label(text: str, expected: str) -> None:
    """금융 단서가 있는 줄에서는 금액 라벨 뒤의 번호도 계좌번호다."""
    # when
    masked = review_text(text)

    # then
    assert masked == expected


@pytest.mark.parametrize("text", ["1101-1996-123456", "1101 1996 123456"])
def test_doc02_ac7_unknown_number_is_masked_only_for_external(text: str) -> None:
    """종류를 알 수 없는 번호는 외부 전송용에서만 가린다."""
    # when
    masked = (review_text(text), external_text(text))

    # then
    assert masked == (text, "[번호]")


@pytest.mark.parametrize(
    ("names", "addresses", "missing"),
    [
        ([], ["가상로 12"], "이름"),
        (["홍길동"], [], "주소"),
        (["홍"], ["가상로 12"], "이름"),
        (["홍길동"], ["   "], "주소"),
        ([" 홍 "], [], "이름과 주소"),
    ],
)
def test_doc02_ac12_missing_name_or_address_is_blocked(
    names: list[str], addresses: list[str], missing: str
) -> None:
    """유효한 이름이나 주소가 없으면 외부 전송용을 만들지 않는다."""
    # when
    with pytest.raises(MaskingFailedException) as error:
        mask_for_external("특약 없음", names, addresses)

    # then
    assert error.value.message.startswith(f"{missing} 정보가 없어")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("홍길동은 동의한다", "[이름]은 동의한다"),
        ("홍 길 동 확인", "[이름] 확인"),
        ("대리인: 김철수", "대리인: [이름]"),
        ("성명 이영희", "성명 [이름]"),
        ("임대인 동의 없이", "임대인 동의 없이"),
        ("이름으로 계약한다", "이름으로 계약한다"),
    ],
)
def test_doc02_ac10_names_are_masked_for_external(text: str, expected: str) -> None:
    """구조화 결과의 이름과 라벨 뒤의 이름을 가린다."""
    # when
    masked = external_text(text)

    # then
    assert masked == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("서울특별시 강남구 가상로 12, 101동 202호 인도", "[주소] 인도"),
        ("서울특별시강남구가상로12,101동202호 인도", "[주소] 인도"),
        ("가상로 12 건물", "[주소] 건물"),
        ("경기도 성남시 분당구 예시로 34 소재", "[주소] 소재"),
        ("소재지: 가상빌라 3층 전부", "소재지: [주소]"),
        ("가상로 123 건물", "가상로 123 건물"),
    ],
)
def test_doc02_ac11_addresses_are_masked_for_external(text: str, expected: str) -> None:
    """목록의 주소, 주소 형식, 라벨 뒤의 주소를 가린다."""
    # when
    masked = external_text(text)

    # then
    assert masked == expected


def residence_texts(text: str) -> list[str]:
    """검토용 결과에서 거주지 주소로 기록한 부분을 돌려준다."""
    result = mask_for_review(make_document(text))
    return [
        result.pages[0].text[d.start : d.end]
        for d in result.detections
        if d.kind == "residence_address"
    ]


def test_doc02_ac8_only_residence_address_is_recorded() -> None:
    """이름과 주소는 남기고 거주지 주소의 위치만 기록한다."""
    # given
    text = (
        "소재지: 서울특별시 강남구 가상로 12, 101동 202호\n"
        "임대인 홍길동 010-1234-5678\n"
        "주소: 경기도 성남시 분당구 예시로 34"
    )

    # when
    masked = review_text(text)
    recorded = residence_texts(text)

    # then
    assert masked == text.replace("010-1234-5678", "[전화번호]")
    assert recorded == ["경기도 성남시 분당구 예시로 34"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("소유자 홍길동\n서울특별시 강남구 가상로 12", 1),
        ("서울특별시 강남구 가상로 12\n소유자 홍길동", 0),
        ("임차인\n\n\n서울특별시 강남구 가상로 12", 0),
        ("소유자 홍길동\n도로명주소 서울특별시 강남구 가상로 12", 0),
        ("임대인 부동산의 표시 서울특별시 강남구 가상로 12", 0),
    ],
)
def test_doc02_ac9_nearest_label_decides_residence(text: str, expected: int) -> None:
    """가장 가까운 라벨이 사람을 가리킬 때만 거주지 주소로 기록한다."""
    # when
    recorded = residence_texts(text)

    # then
    assert len(recorded) == expected


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        ("연락처 010-1234\n-5678", "전화번호", "5678"),
        ("번호 900101-\n1234567", "주민등록번호", "1234567"),
        ("메일 test.user@exam\nple.com", "이메일", "test.user"),
    ],
)
def test_doc02_ac13_remaining_pii_is_blocked(text: str, kind: str, value: str) -> None:
    """가리지 못한 개인정보가 있으면 종류만 알리고 텍스트를 돌려주지 않는다."""
    # when
    with pytest.raises(MaskingFailedException) as error:
        external_text(text)

    # then
    assert f"({kind})" in error.value.message
    assert value not in error.value.message


ALL_PII_TEXT = (
    "900101-1234567 010-1234-5678 test.user@example.com\n"
    "생년월일 1990-01-01\n"
    "국민은행 123-456-789012\n"
    "번호 1101-1996-123456\n"
    "임대인: 홍길동\n"
    "주소: 서울특별시 강남구 가상로 12"
)
ALL_PII_VALUES = (
    "900101-1234567",
    "010-1234-5678",
    "test.user@example.com",
    "1990-01-01",
    "123-456-789012",
    "1101-1996-123456",
    "홍길동",
    "가상로 12",
)


def test_doc02_ac14_text_without_pii_is_unchanged() -> None:
    """읽지 못한 페이지와 개인정보가 없는 페이지는 그대로 돌려준다."""
    # given
    text = "반려동물은 임대인 동의 없이 키울 수 없다."
    document = ExtractedDocument(
        pages=[
            PageText(page_number=1, text="", method="ocr", readable=False),
            PageText(page_number=2, text=text, method="text", readable=True),
        ]
    )

    # when
    result = mask_for_review(document)
    external = external_text(text)

    # then
    assert [(p.page_number, p.text, p.readable) for p in result.pages] == [
        (1, "", False),
        (2, text, True),
    ]
    assert result.detections == []
    assert external == text


def test_doc02_ac15_pii_is_not_logged_or_saved(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """성공과 실패 어느 쪽에서도 개인정보를 남기거나 파일을 만들지 않는다."""
    # given
    caplog.set_level(logging.DEBUG)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    real_open = builtins.open
    written: list[object] = []

    def spy_open(file: object, mode: str = "r", *args: object, **kwargs: object):
        """쓰기 모드로 연 파일을 기록한다."""
        if set(mode) & set("wax+"):
            written.append(file)
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)
    errors = []

    # when
    mask_for_review(make_document(ALL_PII_TEXT))
    external_text(ALL_PII_TEXT)
    for text, names in ((ALL_PII_TEXT, ()), ("010-1234\n-5678", ("홍길동",))):
        with pytest.raises(MaskingFailedException) as error:
            external_text(text, names=names)
        errors.append(str(error.value))
    output = capsys.readouterr()

    # then
    exposed = caplog.text + output.out + output.err + "".join(errors)
    assert not [value for value in ALL_PII_VALUES if value in exposed]
    assert written == []
    assert list(tmp_path.iterdir()) == []


def test_doc02_ac16_works_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """네트워크를 막아도 두 용도 모두 정해진 형식으로 동작한다."""

    # given
    def block(*args: object, **kwargs: object) -> None:
        """네트워크 연결 시도를 실패시킨다."""
        raise AssertionError("네트워크에 연결하면 안 됩니다.")

    monkeypatch.setattr(socket, "socket", block)
    monkeypatch.setattr(socket, "create_connection", block)

    # when
    review = mask_for_review(make_document(ALL_PII_TEXT))
    external = external_text(ALL_PII_TEXT)

    # then
    assert isinstance(review, MaskedDocument)
    assert isinstance(external, str)
    assert not [value for value in ALL_PII_VALUES if value in external]
