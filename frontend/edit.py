"""값 수정, 확인 해제, 항목 추가·삭제 (R18, R19). dict만 다룬다."""

PARTY_GROUPS = {"landlords": "landlord", "tenants": "tenant", "agents": "agent"}
RIGHT_GROUPS = {
    "gapgu_restrictions": "gapgu",
    "mortgages": "mortgage",
    "eulgu_restrictions": "eulgu",
}
RESTRICTION_KINDS = [
    "압류",
    "가압류",
    "가처분",
    "가등기",
    "경매개시결정",
    "신탁",
    "전세권",
    "임차권",
    "기타",
]
MORTGAGE_KINDS = ["근저당권", "저당권"]


def blank() -> dict:
    return {"value": None, "source_text": None, "confidence": "low", "confirmed": False}


def set_value(field: dict, value: object) -> None:
    """값을 고치면 다시 확인해야 한다."""
    field["value"] = None if value == "" else value
    field["confirmed"] = False


def next_id(used: dict[str, int], prefix: str, ids: list[str]) -> str:
    """지금까지 쓴 가장 큰 번호의 다음 번호. 삭제한 ID는 다시 쓰지 않는다."""
    numbers = [int(i.rpartition("-")[2]) for i in ids if i.rpartition("-")[2].isdigit()]
    used[prefix] = max([used.get(prefix, 0), *numbers]) + 1
    return f"{prefix}-{used[prefix]}"


def remember_ids(used: dict[str, int], body: dict) -> None:
    """지우기 전의 번호까지 기억한다."""
    contract, registry = body.get("contract"), body.get("registry")
    groups = []
    if contract:
        groups += [(p, contract[g], "party_id") for g, p in PARTY_GROUPS.items()]
    if registry:
        groups.append(("owner", registry["owners"]["value"] or [], "owner_id"))
        groups += [
            (p, registry[g]["value"] or [], "right_id") for g, p in RIGHT_GROUPS.items()
        ]
    for prefix, items, name in groups:
        for item in items:
            number = item[name].rpartition("-")[2]
            if number.isdigit():
                used[prefix] = max(used.get(prefix, 0), int(number))


def add_party(contract: dict, group: str, used: dict[str, int]) -> None:
    ids = [p["party_id"] for p in contract[group]]
    contract[group].append(
        {
            "party_id": next_id(used, PARTY_GROUPS[group], ids),
            "name": blank(),
            "address": blank(),
        }
    )


def add_owner(registry: dict, used: dict[str, int]) -> None:
    owners = registry["owners"]
    items = owners["value"] or []
    owner_id = next_id(used, "owner", [o["owner_id"] for o in items])
    owners["value"] = [
        *items,
        {"owner_id": owner_id, "name": blank(), "address": blank()},
    ]
    owners["confirmed"] = False


def remove_owner(registry: dict, index: int) -> None:
    del registry["owners"]["value"][index]
    registry["owners"]["confirmed"] = False


def add_right(registry: dict, group: str, used: dict[str, int]) -> None:
    field = registry[group]
    items = field["value"] or []
    right = {
        "right_id": next_id(used, RIGHT_GROUPS[group], [r["right_id"] for r in items]),
        "rank_number": "",
        "status": blank(),
        "partially_cancelled": False,
        "kind": "근저당권" if group == "mortgages" else "기타",
    }
    if group == "mortgages":
        right["max_claim_amount"] = blank()
    field["value"] = [*items, right]
    field["confirmed"] = False


def remove_right(registry: dict, group: str, index: int) -> None:
    del registry[group]["value"][index]
    registry[group]["confirmed"] = False


def set_right(registry: dict, group: str, index: int, name: str, value: object) -> None:
    """종류, 순위번호, 일부 말소는 목록의 확인에 속한다."""
    right = registry[group]["value"][index]
    right[name] = value
    registry[group]["confirmed"] = False
    if name == "kind" and value == "근저당권" and not right.get("max_claim_amount"):
        right["max_claim_amount"] = blank()


def no_rights(registry: dict, group: str) -> None:
    """찾지 못한 권리 목록을 '권리 없음'으로 정한다."""
    set_value(registry[group], [])


def _renumber(field: dict, terms: list[dict]) -> None:
    field["value"] = [{**t, "number": n} for n, t in enumerate(terms, 1)]
    field["confirmed"] = False


def add_term(contract: dict) -> None:
    field = contract["special_terms"]
    _renumber(field, [*(field["value"] or []), {"number": 0, "text": ""}])


def remove_term(contract: dict, index: int) -> None:
    field = contract["special_terms"]
    terms = list(field["value"])
    del terms[index]
    _renumber(field, terms)


def set_term(contract: dict, index: int, text: str) -> None:
    field = contract["special_terms"]
    field["value"][index]["text"] = text
    field["confirmed"] = False
