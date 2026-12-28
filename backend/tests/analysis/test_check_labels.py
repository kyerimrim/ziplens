"""ANL-03 라벨을 붙인 가상 문서 쌍. 구조화부터 대조까지 실제 함수를 거친다."""

import pytest

from backend.analysis.check import check_documents
from backend.analysis.contract import structure_contract
from backend.analysis.registry import structure_registry
from backend.document.review import identity
from backend.document.review.schemas import AnalyzeRequest
from backend.document.review.service import prepare_analysis
from backend.tests.analysis.check_samples import NOW
from backend.tests.analysis.contract_samples import realtor_form_pages
from backend.tests.analysis.helpers import make_document
from backend.tests.analysis.registry_samples import (
    EULGU,
    GAPGU,
    ISSUED,
    KIM_HOME,
    TITLE,
    registry_lines,
)

OWN = "1 소유권보존 2015년3월2일 제100호 소유자 {} {}-*******"


def own(name: str = "홍길동", front: str = "800101") -> list[str]:
    """소유자가 한 명인 갑구를 만든다."""
    return [OWN.format(name, front), KIM_HOME]


CO_OWNERS = [
    "1 소유권보존 2015년3월2일 제100호 공유자",
    "지분 2분의 1",
    "홍길동 800101-*******",
    KIM_HOME,
    "지분 2분의 1",
    "이영희 850505-*******",
    KIM_HOME,
]
GENERAL = {
    "header": "등기사항전부증명서(말소사항 포함) - 건물 -",
    "display": "[건물] 서울특별시 강남구 가상동 12-3",
    "title": TITLE[:5],
}

_ADDRESS = "ADDRESS:contract.property_address"
_OWNER = "OWNER:contract.landlords[landlord-1].name"
_IDENTITY = "IDENTITY:contract.landlords[landlord-1].name"


def _owner_row(number: int) -> str:
    return f"OWNER:registry.owners[owner-{number}].name"


def _labels(**changes: tuple | None) -> list[tuple[str, str, str]]:
    """정상 쌍의 라벨에서 바뀌는 규칙만 바꾼다. 값은 (id, 상태, 코드)의 목록이다."""
    labels = {
        "address": [(_ADDRESS, "신호 없음", "ADDRESS_MATCH")],
        "owner": [(_OWNER, "신호 없음", "OWNER_MATCH")],
        "identity": [(_IDENTITY, "신호 없음", "IDENTITY_MATCH")],
        "gapgu": [_no_right("GAPGU_RIGHT", "gapgu_restrictions")],
        "mortgage": [_no_right("MORTGAGE", "mortgages")],
        "eulgu": [_no_right("EULGU_RIGHT", "eulgu_restrictions")],
        "issued": [
            (
                "ISSUED_DATE:registry.issued_date",
                "신호 없음",
                "REGISTRY_ISSUED_TODAY",
            )
        ],
    }
    return [row for rows in {**labels, **changes}.values() for row in rows]


def _no_right(rule: str, name: str) -> tuple[str, str, str]:
    return f"{rule}:registry.{name}", "신호 없음", "NO_ACTIVE_RIGHT"


def _right(rule: str, name: str, right_id: str) -> list[tuple[str, str, str]]:
    return [(f"{rule}:registry.{name}[{right_id}]", "확인 필요", "RIGHT_ACTIVE")]


def _check(code: str, row: str) -> list[tuple[str, str, str]]:
    return [(row, "확인 필요", code)]


# 이름: (계약서에서 바꿀 글, 등기부 인자, 발급 줄, 라벨)
CASES = {
    "정상": ({}, {}, ISSUED, _labels()),
    "주소 불일치": (
        {"가상로 12": "가산로 12"},
        {},
        ISSUED,
        _labels(address=_check("ADDRESS_MISMATCH", _ADDRESS)),
    ),
    "호수 불일치": (
        {"202호": "203호"},
        {},
        ISSUED,
        _labels(address=_check("UNIT_MISMATCH", _ADDRESS)),
    ),
    "소유자 불일치": (
        {},
        {"gapgu": own("이영희", "850505")},
        ISSUED,
        _labels(
            owner=_check("LANDLORD_NOT_OWNER", _OWNER)
            + _check("OWNER_NOT_IN_CONTRACT", _owner_row(1)),
            identity=[(_IDENTITY, "점검 보류", "IDENTITY_UNAVAILABLE")],
        ),
    ),
    "빠진 공유자": (
        {},
        {"gapgu": CO_OWNERS},
        ISSUED,
        _labels(
            owner=[(_OWNER, "신호 없음", "OWNER_MATCH")]
            + _check("OWNER_NOT_IN_CONTRACT", _owner_row(2))
        ),
    ),
    "신원 불일치": (
        {},
        {"gapgu": own(front="750101")},
        ISSUED,
        _labels(identity=_check("IDENTITY_MISMATCH", _IDENTITY)),
    ),
    "갑구 제한": (
        {},
        {"gapgu": own() + GAPGU[2:]},
        ISSUED,
        _labels(gapgu=_right("GAPGU_RIGHT", "gapgu_restrictions", "gapgu-1")),
    ),
    "근저당권": (
        {},
        {"eulgu": EULGU[:2]},
        ISSUED,
        _labels(mortgage=_right("MORTGAGE", "mortgages", "mortgage-1")),
    ),
    "전세권": (
        {},
        {"eulgu": [EULGU[2].replace("2 ", "1 ", 1), EULGU[3]]},
        ISSUED,
        _labels(eulgu=_right("EULGU_RIGHT", "eulgu_restrictions", "eulgu-1")),
    ),
    "오래된 등기부": (
        {},
        {},
        ISSUED.replace("12월28일", "11월02일"),
        _labels(issued=_check("REGISTRY_OUTDATED", "ISSUED_DATE:registry.issued_date")),
    ),
    "일반 건물": (
        {},
        GENERAL,
        ISSUED,
        _labels(address=[(_ADDRESS, "신호 없음", "ADDRESS_MATCH_NO_UNIT")]),
    ),
}


def _confirm(value: object) -> None:
    """모든 필드의 confirmed를 켠다."""
    if isinstance(value, dict):
        if "confirmed" in value:
            value["confirmed"] = True
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            _confirm(item)


@pytest.mark.parametrize("name", CASES)
def test_anl03_ac2_labelled_pairs(name):
    """구조화, 신원 비교, 확인, 분석 준비를 거친 결과가 라벨과 같은지 확인한다."""
    # given
    changes, parts, issued, labels = CASES[name]
    text = "\n".join(realtor_form_pages()[0])
    for before, after in changes.items():
        assert before in text
        text = text.replace(before, after)
    lines = registry_lines(**{"gapgu": own(), "eulgu": ["기록사항 없음"], **parts})
    contract = structure_contract(make_document(text))
    registry = structure_registry(make_document("\n".join([*lines[:-1], issued])))
    body = {
        "contract": contract.fields.model_dump(mode="json"),
        "registry": registry.fields.model_dump(mode="json"),
        "identity_matches": [
            m.model_dump() for m in identity.compare(contract, registry, "id")
        ],
        "contract_extraction_id": "id",
        "registry_extraction_id": "id",
        "masking_states": [],
    }
    _confirm(body["contract"])
    _confirm(body["registry"])
    # when
    prepared = prepare_analysis(AnalyzeRequest.model_validate(body))
    result = check_documents(prepared, NOW)
    # then
    assert [(s.signal_id, s.status.value, s.reason_code) for s in result.signals] == (
        labels
    )
