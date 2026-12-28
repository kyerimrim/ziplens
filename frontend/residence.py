"""거주지 주소 모으기와 가리기 (R15). 화면과 분리한 순수 함수다."""

HIDDEN = "[거주지 주소 숨김]"


def addresses(body: dict) -> list[str]:
    """지금 값에 있는 모든 당사자와 소유자의 주소."""
    contract, registry = body.get("contract"), body.get("registry")
    people = []
    if contract:
        people += [p for g in ("landlords", "tenants", "agents") for p in contract[g]]
    if registry:
        people += registry["owners"]["value"] or []
    return [p["address"]["value"] for p in people if p["address"]["value"]]


def properties(body: dict) -> list[str]:
    """가리지 않는 부동산 소재지."""
    contract, registry = body.get("contract"), body.get("registry")
    fields = [contract["property_address"]] if contract else []
    if registry:
        fields += [registry["property_address"], registry["road_address"]]
    return [f["value"] for f in fields if f["value"]]


def _compact(text: str) -> str:
    return "".join(text.split())


def mask(text: str, residences: list[str], kept: list[str]) -> str:
    """공백 차이를 무시하고 긴 주소부터 표시한 뒤 거주지인 부분만 바꾼다."""
    positions = [i for i, char in enumerate(text) if not char.isspace()]
    compact = "".join(text[i] for i in positions)
    property_keys = {_compact(a) for a in kept} - {""}
    found = {(key, True) for key in property_keys}
    found |= {
        (key, False) for key in {_compact(a) for a in residences} - property_keys - {""}
    }
    labels: list[bool | None] = [None] * len(compact)
    for key, is_property in sorted(found, key=lambda x: (-len(x[0]), x[1])):
        start = compact.find(key)
        while start >= 0:
            for i in range(start, start + len(key)):
                if labels[i] is None:
                    labels[i] = is_property
            start = compact.find(key, start + 1)

    parts, done, i = [], 0, 0
    while i < len(compact):
        if labels[i] is not False:
            i += 1
            continue
        end = i
        while end + 1 < len(compact) and labels[end + 1] is False:
            end += 1
        parts += [text[done : positions[i]], HIDDEN]
        done, i = positions[end] + 1, end + 1
    return "".join(parts) + text[done:]
