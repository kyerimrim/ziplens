"""건물 종류, 주소 요소 비교, ADDRESS 판정 (R8~R11)."""

from backend.analysis.check.address import Address, parse
from backend.analysis.check.common import evidence, hold, signal
from backend.analysis.schemas import ContractFields, RegistryFields
from backend.core.signals import Signal

_PATH = "contract.property_address"


def check_address(
    contract: ContractFields, registry: RegistryFields, pending: dict[str, str]
) -> Signal:
    """계약서 주소를 같은 체계의 등기부 주소와 비교한다."""
    paths = (_PATH, "registry.property_address")
    fields = (contract.property_address, registry.property_address)
    items = [evidence(p, f, p not in pending) for p, f in zip(paths, fields)]
    code = hold(pending, *paths)
    if not code:
        wanted = parse(contract.property_address.value)
        lot = parse(registry.property_address.value)
        road = registry.road_address
        if wanted.system == "도로명":
            confirmed = road.value is not None and road.confirmed
            items.append(evidence("registry.road_address", road, confirmed))
        code = _judge(wanted, lot, registry)
    return signal("ADDRESS", _PATH, code, items)


def _judge(wanted: Address, lot: Address, registry: RegistryFields) -> str:
    """R11의 순서로 먼저 해당하는 코드를 고른다."""
    if not (wanted.system and lot.system) or wanted.many_lots or lot.many_lots:
        return "ADDRESS_UNPARSABLE"
    target = lot
    if wanted.system == "도로명":
        road = registry.road_address
        if road.value is None or not road.confirmed:
            return "ROAD_ADDRESS_UNAVAILABLE"
        target = parse(road.value)
        if not target.system or target.many_lots:
            return "ADDRESS_UNPARSABLE"
    if lot.system != "지번" or target.system != wanted.system:
        return "ADDRESS_TYPE_MISMATCH"

    different, missing = _compare(wanted, target)
    if different:
        return "ADDRESS_MISMATCH"
    units = [(wanted.dong, lot.dong), (wanted.floor, lot.floor), (wanted.ho, lot.ho)]
    if any(a and b and a != b for a, b in units):
        return "UNIT_MISMATCH"
    if missing:
        return "ADDRESS_INCOMPLETE"
    if _general(registry.property_address.source_text):
        one_sided = any(bool(a) != bool(b) for a, b in units)
        return "ADDRESS_MATCH_NO_UNIT" if one_sided else "ADDRESS_MATCH"
    if not (wanted.ho and lot.ho) or bool(wanted.dong) != bool(lot.dong):
        return "UNIT_MISSING"
    return "ADDRESS_MATCH"


def _compare(a: Address, b: Address) -> tuple[bool, bool]:
    """(값이 다른가, 누락이 있는가)를 돌려준다."""
    different = (a.special, a.main, a.sub) != (b.special, b.main, b.sub)
    missing = not (a.sido and b.sido)
    different |= not missing and a.sido != b.sido
    # 붙여 쓴 지역명은 글자가 모두 같으면 같은 것으로 본다.
    if a.region + a.road == b.region + b.road:
        return different, missing
    different |= a.road != b.road
    for name in ("sigungu", "eupmyeon", "dongri"):
        x, y = getattr(a, name), getattr(b, name)
        if x == y:
            continue
        if not x or not y or set(x) < set(y) or set(y) < set(x):
            missing = True
        else:
            different = True
    return different, missing


def _general(source_text: str | None) -> bool:
    """원문의 부동산 표시가 '[건물]'뿐이면 일반 건물이다."""
    text = "".join((source_text or "").split())
    return "[건물]" in text and "[집합건물]" not in text
