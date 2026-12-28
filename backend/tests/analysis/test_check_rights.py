"""ANL-03 권리 판정."""

from typing import get_args

import pytest

from backend.analysis.schemas import Mortgage, Restriction, RightStatus
from backend.tests.analysis.check_samples import (
    codes,
    mortgage,
    of,
    registry,
    restriction,
    run,
    value,
)

LISTS = [
    ("MORTGAGE", "mortgages", mortgage),
    ("GAPGU_RIGHT", "gapgu_restrictions", restriction),
    ("EULGU_RIGHT", "eulgu_restrictions", restriction),
]
PARTIAL = "일부 말소"
UNSURE = "확인되지 않았"


def judged(rule: str, name: str, items: list | None, confirmed: bool = True):
    """권리 목록 하나를 바꿔 대조한다."""
    result = run(r=registry(**{name: value(items, confirmed)}))
    return result, of(result, rule)


@pytest.mark.parametrize(("rule", "name", "make"), LISTS)
def test_anl03_ac12_each_right_is_judged(rule, name, make):
    """권리마다 따로 판정하고 확인된 말소만 이력으로 빼는지 확인한다."""
    # given
    items = [
        make(1),
        make(2, RightStatus.UNKNOWN),
        make(3, RightStatus.CANCELLED),
        make(4, RightStatus.CANCELLED, confirmed=False),
    ]
    # when
    result, signals = judged(rule, name, items)
    # then
    assert [s.reason_code for s in signals] == [
        "RIGHT_ACTIVE",
        "FIELD_UNKNOWN",
        "FIELD_UNCONFIRMED",
    ]
    assert result.cancelled_rights == [f"registry.{name}[{items[2].right_id}]"]


@pytest.mark.parametrize("kind", get_args(Restriction.model_fields["kind"].annotation))
@pytest.mark.parametrize("partial", [True, False])
def test_anl03_ac13_every_restriction_kind(kind, partial):
    """모든 종류가 확인 필요이고 일부 말소만 사유에 덧붙는지 확인한다."""
    # when
    _, signals = judged(
        "GAPGU_RIGHT", "gapgu_restrictions", [restriction(kind=kind, partial=partial)]
    )
    # then
    assert [s.reason_code for s in signals] == ["RIGHT_ACTIVE"]
    assert signals[0].status == "확인 필요"
    assert (PARTIAL in signals[0].reason) is partial


@pytest.mark.parametrize("kind", get_args(Mortgage.model_fields["kind"].annotation))
def test_anl03_ac13_every_mortgage_kind(kind):
    """근저당권과 저당권이 모두 확인 필요인지 확인한다."""
    _, signals = judged("MORTGAGE", "mortgages", [mortgage(kind=kind)])
    assert [s.reason_code for s in signals] == ["RIGHT_ACTIVE"]


@pytest.mark.parametrize(("rule", "name", "make"), LISTS)
@pytest.mark.parametrize(
    ("items", "confirmed", "code"),
    [
        (None, False, "FIELD_MISSING"),
        ([], False, "FIELD_UNCONFIRMED"),
        ([], True, "NO_ACTIVE_RIGHT"),
        ("cancelled", True, "NO_ACTIVE_RIGHT"),
    ],
)
def test_anl03_ac14_list_signal(rule, name, make, items, confirmed, code):
    """목록의 상태에 따른 Signal을 확인한다."""
    # given
    if items == "cancelled":
        items = [make(1, RightStatus.CANCELLED)]
    # when
    _, signals = judged(rule, name, items, confirmed)
    # then
    assert [s.reason_code for s in signals] == [code]


def test_anl03_ac14_unconfirmed_list_keeps_rights():
    """미확인 목록에서도 안의 권리를 판정하는지 확인한다."""
    _, signals = judged("MORTGAGE", "mortgages", [mortgage()], False)
    assert [s.reason_code for s in signals] == ["FIELD_UNCONFIRMED", "RIGHT_ACTIVE"]
    assert "빠진 권리" in signals[0].reason


@pytest.mark.parametrize(
    ("amount", "confirmed"),
    [
        (value(1000), True),
        (value(1000, confirmed=False), False),
        (value(None), False),
    ],
)
def test_anl03_ac15_amount_confirmation(amount, confirmed):
    """채권최고액의 확인 여부가 근거와 사유에 드러나는지 확인한다."""
    # when
    _, signals = judged("MORTGAGE", "mortgages", [mortgage(amount=amount)])
    # then
    assert signals[0].reason_code == "RIGHT_ACTIVE"
    assert signals[0].evidence[-1].path.endswith("max_claim_amount")
    assert signals[0].evidence[-1].confirmed is confirmed
    assert (UNSURE in signals[0].reason) is not confirmed


def test_anl03_ac15_mortgage_without_amount():
    """채권최고액이 없는 저당권은 금액 근거와 안내가 없는지 확인한다."""
    _, signals = judged("MORTGAGE", "mortgages", [mortgage(kind="저당권")])
    assert [e.path.rsplit(".", 1)[1] for e in signals[0].evidence] == [
        "status",
        "kind",
        "rank_number",
        "partially_cancelled",
    ]
    assert UNSURE not in signals[0].reason


@pytest.mark.parametrize("listed", [False, True])
def test_anl03_ac27_confirmed_and_unconfirmed(listed):
    """목록이 미확인이면 상태만 확인된 것으로 담는지 확인한다."""
    # given
    items = [mortgage(partial=True), mortgage(2, RightStatus.CANCELLED)]
    # when
    result, signals = judged("MORTGAGE", "mortgages", items, listed)
    # then
    right = signals[-1]
    assert [s.reason_code for s in signals] == (
        ["RIGHT_ACTIVE"] if listed else ["FIELD_UNCONFIRMED", "RIGHT_ACTIVE"]
    )
    assert result.cancelled_rights == ["registry.mortgages[mortgage-2]"]
    assert [e.confirmed for e in right.evidence[:4]] == [True, listed, listed, listed]
    assert (PARTIAL in right.reason) is listed
    assert (UNSURE in right.reason) is not listed
    assert codes(result, "GAPGU_RIGHT") == ["NO_ACTIVE_RIGHT"]
