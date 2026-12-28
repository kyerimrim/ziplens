"""ANL-03 주소 대조."""

import pytest

from backend.tests.analysis.check_samples import (
    ADDRESS,
    CONTRACT_ADDRESS,
    ROAD,
    codes,
    contract,
    of,
    registry,
    run,
    value,
)

BASE = "서울특별시 강남구 가상동 12-3"
ROAD_CONTRACT = "서울특별시 강남구 가상로 12, 202호 (가상동, 가상빌라)"


def address_code(text: str, reg=None, mark: str | None = "[집합건물]") -> str:
    """계약서 주소와 등기부를 대조해 ADDRESS의 reason_code를 돌려준다."""
    reg = reg if reg is not None else registry()
    if isinstance(reg, str):
        reg = registry(reg, mark)
    return codes(run(contract(text), reg), "ADDRESS")[0]


@pytest.mark.parametrize(
    "text",
    [
        "서울 강남구 가상동 12-3번지 2층 202호",
        "서울시강남구 가상동 12-3 가상빌라 제202호",
        "서울특별시 강남구 가상동 １２-３ 202호",
        "서울특별시강남구가상동12-3 202호",
    ],
)
def test_anl03_ac3_notation_differences_match(text):
    """표기만 다른 주소는 같고 evidence에는 원래 값이 남는지 확인한다."""
    # when
    signal = of(run(contract(text)), "ADDRESS")[0]
    # then
    assert signal.reason_code == "ADDRESS_MATCH"
    assert signal.evidence[0].value == text


def test_anl03_ac3_old_sido_and_basement():
    """옛 시·도 이름과 지하 표기를 같게 보는지 확인한다."""
    # when
    old = address_code(
        "강원도 춘천시 가상동 1 202호", "강원특별자치도 춘천시 가상동 1 제202호"
    )
    basement = address_code(f"{BASE} B1층 B01호", f"{BASE} 제지하1층 제비01호")
    # then
    assert (old, basement) == ("ADDRESS_MATCH", "ADDRESS_MATCH")


@pytest.mark.parametrize(
    "text",
    [
        "부산광역시 강남구 가상동 12-3 202호",
        "서울특별시 서초구 가상동 12-3 202호",
        "서울특별시 강남구 나상동 12-3 202호",
        "서울특별시 강남구 가상동 13-3 202호",
        "서울특별시 강남구 가상동 12-4 202호",
        "서울특별시 강남구 가상동 산 12-3 202호",
        "서울특별시 강남구 가상동 12 202호",
    ],
)
def test_anl03_ac4_lot_component_differs(text):
    """지번 요소 하나가 다르면 불일치인지 확인한다."""
    assert address_code(text) == "ADDRESS_MISMATCH"


@pytest.mark.parametrize(
    "text", ["서울특별시 강남구 가산로 12 202호", "서울특별시 강남구 가상로 지하 12"]
)
def test_anl03_ac4_road_component_differs(text):
    """도로명이나 지하 여부가 다르면 불일치인지 확인한다."""
    assert address_code(text) == "ADDRESS_MISMATCH"


@pytest.mark.parametrize(
    "text",
    [
        "부산광역시 부산진구 가상동 1 202호",
        "제주특별자치도 제주시 가상동 1 202호",
        "서울특별시 중구 을지로3가 1 202호",
        "서울특별시 중구 가상동 1 가동 202호",
    ],
)
def test_anl03_ac3_ambiguous_tokens_are_read(text):
    """시·도 약칭, '로3가', '가동'을 잘못 읽지 않는지 확인한다."""
    assert address_code(text, text) == "ADDRESS_MATCH"


def test_anl03_ac5_road_contract():
    """도로명 계약서는 road_address와 비교하고 동·호는 소재지번에서 비교한다."""
    # when
    signal = of(run(contract(ROAD_CONTRACT)), "ADDRESS")[0]
    other = address_code(ROAD_CONTRACT.replace("202호", "203호"))
    # then
    assert signal.reason_code == "ADDRESS_MATCH"
    assert [e.value for e in signal.evidence] == [ROAD_CONTRACT, ADDRESS, ROAD]
    assert other == "UNIT_MISMATCH"


@pytest.mark.parametrize("road", [value(None), value(ROAD, confirmed=False)])
def test_anl03_ac5_road_address_unavailable(road):
    """도로명주소가 없거나 미확인이면 도로명 계약서만 보류인지 확인한다."""
    # given
    reg = registry(road_address=road)
    # when / then
    assert address_code(ROAD_CONTRACT, reg) == "ROAD_ADDRESS_UNAVAILABLE"
    assert address_code(CONTRACT_ADDRESS, reg) == "ADDRESS_MATCH"


def test_anl03_ac6_general_building():
    """일반 건물은 한쪽에만 있는 호를 보류하지 않는지 확인한다."""
    # given
    reg = registry(BASE, "[건 물]")
    # when
    same = of(run(contract(BASE), reg), "ADDRESS")[0]
    unit = of(run(contract(f"{BASE} 202호"), reg), "ADDRESS")[0]
    # then
    assert (same.reason_code, unit.reason_code) == (
        "ADDRESS_MATCH",
        "ADDRESS_MATCH_NO_UNIT",
    )
    assert same.status == unit.status == "신호 없음"
    assert "비교하지 못" in unit.reason
    assert address_code(f"{BASE} 나동", f"{BASE} 가동", "[건물]") == "UNIT_MISMATCH"


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("강남구 가상동 12-3 202호", "ADDRESS_INCOMPLETE"),
        ("협의", "ADDRESS_UNPARSABLE"),
        ("서울특별시 강남구 가상동 12-3, 12-4 202호", "ADDRESS_UNPARSABLE"),
        ("서울특별시 강남구 가상동 12-3 외 2필지 202호", "ADDRESS_UNPARSABLE"),
        ("서울특별시 강남구 가상로 12 가상동 12-3 202호", "ADDRESS_UNPARSABLE"),
        ("강남구 가상동 13 202호", "ADDRESS_MISMATCH"),
    ],
)
def test_anl03_ac7_incomparable(text, code):
    """비교할 수 없는 주소는 예외 없이 보류인지 확인한다."""
    assert address_code(text) == code


def test_anl03_ac7_partial_sigungu_and_reasons():
    """시·군·구의 일부만 있으면 누락이고 사유가 불일치와 다른지 확인한다."""
    # given
    reg = registry("경기도 성남시 분당구 가상동 1 제202호")
    # when
    missing = of(run(contract("경기도 분당구 가상동 1 202호"), reg), "ADDRESS")[0]
    wrong = of(run(contract("경기도 분당구 가상동 2 202호"), reg), "ADDRESS")[0]
    # then
    assert missing.reason_code == "ADDRESS_INCOMPLETE"
    assert missing.reason != wrong.reason


@pytest.mark.parametrize("mark", ["[집합건물]", "", None, "[건물] [집합건물]"])
@pytest.mark.parametrize("unit", [" 202호", ""])
def test_anl03_ac23_unit_missing_in_registry(mark, unit):
    """일반 건물이 아니면 등기부에 호가 없을 때 보류인지 확인한다."""
    assert address_code(BASE + unit, BASE, mark) == "UNIT_MISSING"


def test_anl03_ac23_unmarked_building_compares_ho():
    """표시가 없어도 호가 양쪽에 있으면 비교하는지 확인한다."""
    reg = f"{BASE} 제202호"
    assert address_code(f"{BASE} 202호", reg, "") == "ADDRESS_MATCH"
    assert address_code(BASE, reg, "") == "UNIT_MISSING"


@pytest.mark.parametrize(
    ("text", "reg", "code"),
    [
        (BASE, ADDRESS, "UNIT_MISSING"),
        (f"{BASE} 202호", f"{BASE} 101동 제202호", "UNIT_MISSING"),
        (f"{BASE} 101동 202호", f"{BASE} 제202호", "UNIT_MISSING"),
        (f"{BASE} 3층 202호", ADDRESS, "UNIT_MISMATCH"),
        (f"{BASE} 202호", ADDRESS, "ADDRESS_MATCH"),
        (f"{BASE} 201호, 202호", ADDRESS, "UNIT_MISMATCH"),
    ],
)
def test_anl03_ac24_units(text, reg, code):
    """집합건물의 동·층·호 비교를 확인한다."""
    assert address_code(text, reg) == code


def test_anl03_ac25_system_mismatch():
    """필드와 다른 주소 체계는 번호가 달라도 보류인지 확인한다."""
    # given
    road_in_lot = registry("서울특별시 강남구 가상로 99")
    lot_in_road = registry(road_address=value("서울특별시 강남구 가상동 99"))
    # when / then
    assert address_code(CONTRACT_ADDRESS, road_in_lot) == "ADDRESS_TYPE_MISMATCH"
    assert address_code(ROAD_CONTRACT, lot_in_road) == "ADDRESS_TYPE_MISMATCH"
    assert address_code(CONTRACT_ADDRESS, lot_in_road) == "ADDRESS_MATCH"


def test_anl03_ac25_two_lots_in_registry_holds_road_contract():
    """등기부의 소재지번이 둘이면 도로명 계약서도 보류인지 확인한다."""
    reg = registry(f"{BASE}, 12-4 제202호")
    assert address_code(ROAD_CONTRACT, reg) == "ADDRESS_UNPARSABLE"
