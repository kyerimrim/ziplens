"""ANL-02 구역, 주소, 날짜, 소유자, 전체 추출."""

from datetime import date

import pytest

from backend.analysis.registry import structure_registry
from backend.analysis.schemas import RegistryExtraction
from backend.document.service import extract_document
from backend.tests.analysis.helpers import assert_missing, make_document, make_pdf
from backend.tests.analysis.registry_samples import (
    ADDRESS,
    DISPLAY,
    GAPGU,
    ISSUED,
    KIM_HOME,
    LEE_HOME,
    ROAD,
    TITLE,
    extract,
    fields_of,
    owner_names,
    registry_lines,
    summary_of,
)

_LISTS = ("gapgu_restrictions", "mortgages", "eulgu_restrictions")


def test_anl02_ac23_unrelated_text_gives_empty_fields() -> None:
    """등기부가 아니면 예외 없이 모든 항목을 비워서 반환한다."""
    # when
    result = structure_registry(make_document("오늘의 날씨는 맑음입니다.\n점심 메뉴"))

    # then
    assert isinstance(result, RegistryExtraction)
    for name in ("property_address", "road_address", "owners", "issued_date", *_LISTS):
        assert_missing(getattr(result.fields, name))
    assert result.owner_identifiers == []
    assert result.fields.unreadable_pages == []


def test_anl02_ac2_address_sources() -> None:
    """부동산 표시가 없으면 표제부로 만들고, 표시가 다르면 충돌이다."""
    # when
    built = fields_of(display=None)
    conflict = structure_registry(
        make_document(
            "\n".join(registry_lines()),
            "[집합건물] 서울특별시 강남구 가상동 99-9 가상빌라 제2층 제202호",
        )
    ).fields

    # then
    assert built.property_address.value == ADDRESS
    assert built.road_address.value == ROAD
    assert conflict.property_address.value is None
    assert conflict.property_address.confidence == "low"


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        ([ISSUED], date(2026, 12, 28)),
        (["발급일 2026년12월1일"], date(2026, 12, 1)),
        (["발행일 : 2026.12.02"], date(2026, 12, 2)),
        ([], None),
        ([ISSUED, "발급일 2026년12월1일"], None),
    ],
)
def test_anl02_ac4_issued_date(lines: list[str], expected: date | None) -> None:
    """접수일이 아니라 열람일이나 발급일을 쓴다."""
    # when
    text = "\n".join(registry_lines()[:-1] + lines)
    issued = structure_registry(make_document(text)).fields.issued_date

    # then
    assert issued.value == expected


def own(rank: int, purpose: str, *people: str) -> list[str]:
    """소유권 등기 한 건의 줄을 만든다."""
    head = f"{rank} {purpose} 2020년1월{rank}일 제{rank}00호 매매"
    return [head, *people]


def person(label: str, name: str, number: str | None, home: str | None) -> list[str]:
    """소유자 한 명의 줄을 만든다."""
    first = " ".join(filter(None, [label, name, number]))
    return [first, *([home] if home else [])]


A = person("소유자", "김철수", "900101-*******", KIM_HOME)
B = person("소유자", "이영희", "920202-*******", LEE_HOME)
C = person("소유자", "박민수", "930303-*******", LEE_HOME)
SHARE = "지분 3분의 1"
THREE = [
    "공유자",
    SHARE,
    "김철수 900101-*******",
    KIM_HOME,
    SHARE,
    "이영희 920202-*******",
    LEE_HOME,
    SHARE,
    "박민수 930303-*******",
    LEE_HOME,
]
NEW = ["공유자", "지분 2분의 1", "정하늘 940404-*******", KIM_HOME]


def test_anl02_ac5_current_owners() -> None:
    """소유권 등기를 순서대로 적용해 현재 소유자를 구한다."""
    # given
    moved = own(1, "소유권보존", *A) + own(2, "소유권이전", *B)
    moved += own(3, "소유권이전", *C)
    shared = own(1, "소유권보존", *THREE)

    # when
    single = fields_of(gapgu=moved)
    three = fields_of(gapgu=shared)
    replaced = fields_of(gapgu=shared + own(2, "1번김철수지분전부이전", *NEW))
    added = fields_of(gapgu=own(1, "소유권보존", *A) + own(2, "소유권일부이전", *NEW))
    everyone = fields_of(
        gapgu=shared
        + own(
            2,
            "공유자전원지분전부이전",
            "공유자",
            "지분 2분의 1",
            "정하늘 940404-*******",
            KIM_HOME,
            "지분 2분의 1",
            "한바다 950505-*******",
            LEE_HOME,
        )
    )

    # then
    assert owner_names(single) == ["박민수"]
    assert owner_names(three) == ["김철수", "이영희", "박민수"]
    assert owner_names(replaced) == ["이영희", "박민수", "정하늘"]
    assert owner_names(added) == ["김철수", "정하늘"]
    assert owner_names(everyone) == ["정하늘", "한바다"]
    assert [o.owner_id for o in three.owners.value] == [
        "owner-1",
        "owner-2",
        "owner-3",
    ]


def test_anl02_ac6_cancelled_renamed_and_trust() -> None:
    """말소된 이전은 빼고, 표시변경과 신탁을 반영한다."""
    # given
    first = own(1, "소유권보존", *A)

    # when
    cancelled = fields_of(
        gapgu=first
        + own(2, "소유권이전", *B)
        + ["3 2번소유권이전등기말소 2021년1월1일 제1호 합의해제"]
    )
    renamed = fields_of(
        gapgu=first
        + [
            "1-1 1번등기명의인표시변경 2021년1월1일 제2호 전거",
            f"김철수의 주소 {LEE_HOME}",
        ]
    )
    trust = fields_of(
        gapgu=first
        + own(
            2,
            "소유권이전",
            *person("수탁자", "주식회사가상신탁", "110111-1234567", ROAD),
        )
        + ["신탁 신탁원부 제2020-1호"]
    )

    # then
    assert owner_names(cancelled) == ["김철수"]
    assert renamed.owners.value[0].address.value == LEE_HOME
    assert owner_names(trust) == ["주식회사가상신탁"]
    assert [r.kind for r in trust.gapgu_restrictions.value] == ["신탁"]


def test_anl02_ac3_trustee_is_owner() -> None:
    """한 칸에 소유권이전과 신탁이 있으면 수탁자가 현재 소유자다."""
    # when
    fields = fields_of(
        gapgu=own(1, "소유권보존", *A)
        + [
            "3",
            "소유권이전",
            "신탁",
            "2020년1월1일",
            "제1호",
            "수탁자 주식회사가상신탁 110111-1234567",
            ROAD,
            "신탁원부 제2020-1호",
        ]
    )

    # then
    assert owner_names(fields) == ["주식회사가상신탁"]
    assert [(r.kind, r.rank_number) for r in fields.gapgu_restrictions.value] == [
        ("신탁", "3")
    ]


@pytest.mark.parametrize(
    ("first", "second", "count"),
    [
        (("900101-*******", KIM_HOME), ("910101-*******", KIM_HOME), 2),
        (("900101-*******", KIM_HOME), ("900101-*******", KIM_HOME), 1),
        ((None, KIM_HOME), ("900101-*******", KIM_HOME), 2),
        ((None, KIM_HOME), (None, KIM_HOME), 2),
        (("900101-*******", None), ("900101-*******", KIM_HOME), 2),
        (("900101-*******", None), ("900101-*******", None), 2),
    ],
)
def test_anl02_ac7_same_name_owners(first: tuple, second: tuple, count: int) -> None:
    """이름, 앞 6자리, 주소가 모두 같을 때만 한 명으로 합친다."""
    # given
    lines = ["공유자"]
    for number, home in (first, second):
        lines += ["지분 2분의 1", " ".join(filter(None, ["김철수", number]))]
        lines += [home] if home else []

    # when
    owners = fields_of(gapgu=own(1, "소유권보존", *lines)).owners.value

    # then
    assert len(owners) == count
    if count == 2:
        assert [o.name.confidence for o in owners] == ["low", "low"]


def test_anl02_ac9_owner_front_numbers() -> None:
    """현재 소유자의 유효한 앞 6자리만 owner_id에 연결한다."""
    # given
    lines = [
        "공유자",
        SHARE,
        "김철수 900101-*******",
        KIM_HOME,
        SHARE,
        "이영희 991399-*******",
        LEE_HOME,
        SHARE,
        "주식회사가상 110111-1234567",
        ROAD,
    ]

    # when
    result = extract(gapgu=own(1, "소유권보존", *B) + own(2, "소유권이전", *lines))

    # then
    assert [
        (i.owner_id, i.resident_number_front) for i in result.owner_identifiers
    ] == [("owner-1", "900101"), ("owner-2", None), ("owner-3", None)]


def test_anl02_ac8_undetermined_owner() -> None:
    """빠질 사람이 없거나 본문과 요약이 다르면 소유자를 확정하지 않는다."""
    # when
    absent = extract(
        gapgu=own(1, "소유권보존", *A) + own(2, "1번홍길동지분전부이전", *NEW)
    )
    differs = extract(summary=summary_of(owner="이영희"))

    # then
    for result, names in (
        (absent, ("김철수", "정하늘")),
        (differs, ("김철수", "이영희")),
    ):
        owners = result.fields.owners
        assert (owners.value, owners.confidence) == (None, "low")
        assert all(name in owners.source_text for name in names)
        assert result.owner_identifiers == []


def all_fields(value: object) -> list:
    """중첩된 모델까지 모든 Field를 모은다."""
    from pydantic import BaseModel

    from backend.analysis.schemas import Field

    if isinstance(value, list):
        return [f for item in value for f in all_fields(item)]
    if not isinstance(value, BaseModel):
        return []
    found = [value] if isinstance(value, Field) else []
    for name in type(value).model_fields:
        found += all_fields(getattr(value, name))
    return found


def assert_full(fields: object, address: str) -> None:
    """모든 항목을 채운 가상 등기부의 라벨 데이터와 비교한다."""
    assert fields.property_address.value == address
    assert fields.road_address.value == ROAD
    assert fields.issued_date.value == date(2026, 12, 28)
    assert owner_names(fields) == ["김철수"]
    assert fields.owners.value[0].address.value == KIM_HOME
    assert [
        (r.right_id, r.rank_number, r.kind, r.status.value)
        for r in fields.gapgu_restrictions.value
    ] == [("gapgu-1", "2", "가압류", "ACTIVE")]
    assert [
        (r.right_id, r.kind, r.status.value, r.max_claim_amount.value)
        for r in fields.mortgages.value
    ] == [("mortgage-1", "근저당권", "ACTIVE", 120_000_000)]
    assert [(r.right_id, r.kind) for r in fields.eulgu_restrictions.value] == [
        ("eulgu-1", "전세권")
    ]
    for field in all_fields(fields):
        assert (field.confidence, field.confirmed) == ("high", False), field


def pdf_fields(lines: list[str]):
    """가상 PDF를 추출해 구조화한다."""
    data = make_pdf([lines])
    return structure_registry(extract_document([data])).fields


def test_anl02_ac1_condominium_pdf() -> None:
    """집합건물 등기부 PDF의 모든 값을 high로 추출한다."""
    # when
    fields = pdf_fields(registry_lines())

    # then
    assert_full(fields, ADDRESS)


def test_anl02_ac1_split_cells() -> None:
    """칸마다 줄을 나눠 적어도 값이 같다."""
    # given
    gapgu = [
        "1",
        "소유권보존",
        "2015년3월2일",
        "제100호",
        "소유자 김철수",
        "900101-*******",
        KIM_HOME,
        "2",
        "가압류",
        "2021년5월1일",
        "제200호",
        "청구금액 금5,000,000원",
        "채권자 박민수",
    ]
    eulgu = [
        "1",
        "근저당권설정",
        "2020년1월2일",
        "제300호",
        "채권최고액",
        "금120,000,000원",
        "근저당권자 주식회사가상은행",
        "2",
        "전세권설정",
        "2022년2월2일",
        "전세금 금200,000,000원",
    ]

    # when
    fields = pdf_fields(registry_lines(gapgu=gapgu, eulgu=eulgu))

    # then
    assert_full(fields, ADDRESS)


def test_anl02_ac2_building_form() -> None:
    """전유부분이 없는 일반 건물도 같은 조건을 만족한다."""
    # given
    address = "서울특별시 강남구 가상동 12-3"
    title = [*TITLE[:2], f"1 2015년3월2일 {address}", "[도로명주소]", ROAD]

    # when
    fields = pdf_fields(
        registry_lines(
            title=title,
            display=DISPLAY.split(" 가상빌라")[0].replace("집합건물", "건물"),
        )
    )

    # then
    assert_full(fields, address)


def test_anl02_ac27_confirmed_is_independent() -> None:
    """목록의 확인과 항목의 확인은 서로 영향을 주지 않는다."""
    # given
    shares = [
        "공유자",
        "지분 2분의 1",
        "김철수 900101-*******",
        KIM_HOME,
        "지분 2분의 1",
        "이영희 920202-*******",
        LEE_HOME,
    ]
    fields = fields_of(gapgu=own(1, "소유권보존", *shares))

    # when
    fields.owners.confirmed = fields.mortgages.confirmed = True

    # then
    mortgage = fields.mortgages.value[0]
    assert not any(o.name.confirmed for o in fields.owners.value)
    assert not mortgage.status.confirmed
    assert not mortgage.max_claim_amount.confirmed

    other = fields_of(gapgu=GAPGU)
    other.owners.value[0].name.confirmed = True
    other.mortgages.value[0].status.confirmed = True
    assert not other.owners.confirmed
    assert not other.mortgages.confirmed
