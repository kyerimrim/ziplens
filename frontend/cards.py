"""신호를 카드로 묶고, rule_id와 path를 한국어 이름으로 바꾼다 (R11, R12, R14)."""

import re

CHECK, HOLD, NONE = "확인 필요", "점검 보류", "신호 없음"
STATUS_ORDER = (CHECK, HOLD, NONE)

RULE_NAMES = {
    "ADDRESS": "주소 대조",
    "OWNER": "임대인·소유자 이름 대조",
    "IDENTITY": "신원 비교",
    "GAPGU_RIGHT": "갑구 권리 점검",
    "MORTGAGE": "근저당권·저당권 점검",
    "EULGU_RIGHT": "을구의 그 밖의 권리 점검",
    "ISSUED_DATE": "등기부 발급일 점검",
    "TERMS": "특약 점검",
    "TERM_LLM": "특약 AI 점검",
    "TERM_REGISTRATION": "특약 규칙: 전입신고·확정일자",
    "TERM_DEPOSIT_RETURN": "특약 규칙: 보증금 반환",
    "TERM_RENEWAL": "특약 규칙: 계약갱신요구권",
    "TERM_PERIOD": "특약 규칙: 임대차기간",
    "TERM_RENT_INCREASE": "특약 규칙: 차임·보증금 증액",
    "TERM_TERMINATION": "특약 규칙: 계약 해지",
    "TERM_REPAIR": "특약 규칙: 수선 의무",
    "TERM_REIMBURSEMENT": "특약 규칙: 비용 상환·부속물매수",
}

# 검토 화면의 항목 이름과 같게 둔다.
_NAMES = {
    "contract.property_address": "임차주택 소재지",
    "contract.landlords": "임대인",
    "contract.tenants": "임차인",
    "contract.agents": "대리인",
    "contract.deposit": "보증금",
    "contract.monthly_rent": "월세",
    "contract.start_date": "시작일",
    "contract.end_date": "종료일",
    "contract.contract_date": "계약일",
    "contract.special_terms": "특약",
    "registry.property_address": "부동산 주소",
    "registry.road_address": "도로명주소",
    "registry.issued_date": "열람·발급일",
    "registry.owners": "소유자",
    "registry.gapgu_restrictions": "갑구 권리",
    "registry.mortgages": "근저당권·저당권",
    "registry.eulgu_restrictions": "을구의 그 밖의 권리",
}
_ATTRIBUTES = {
    "name": "이름",
    "address": "주소",
    "status": "상태",
    "kind": "종류",
    "rank_number": "순위번호",
    "partially_cancelled": "일부 말소",
    "max_claim_amount": "채권최고액",
}
_PATH = re.compile(r"(\w+\.\w+)(?:\[([^\]]+)\])?(?:\.(\w+))?")
_TERM = re.compile(r"contract\.special_terms\[(\d+)\]")
_LISTS = {
    "contract.landlords",
    "contract.special_terms",
    "registry.owners",
    "registry.gapgu_restrictions",
    "registry.mortgages",
    "registry.eulgu_restrictions",
}
_DOCUMENTS = {"contract": "계약서", "registry": "등기부"}


def label(path: str) -> str:
    """'registry.mortgages[mortgage-1].status' → '근저당권·저당권 mortgage-1 상태'."""
    if path in _DOCUMENTS:
        return _DOCUMENTS[path]
    if path == "registry.owners":
        return "소유자 목록"
    match = _PATH.fullmatch(path)
    if not match or match[1] not in _NAMES:
        return path
    parts = [_NAMES[match[1]], match[2], _ATTRIBUTES.get(match[3], match[3])]
    return " ".join(p for p in parts if p)


def target(item: dict) -> str:
    """근거가 없는 신호도 있어 signal_id에서 대상을 읽는다."""
    return item["signal_id"].partition(":")[2]


def term_number(item: dict) -> str | None:
    match = _TERM.fullmatch(target(item))
    return match[1] if match else None


def is_list(path: str) -> bool:
    """값을 담지 않는 목록 근거."""
    return path in _LISTS


def group(documents: list[dict], terms: list[dict]) -> dict[str, list[list[dict]]]:
    """특약 번호가 같은 신호를 합치고, 가장 주의가 필요한 상태의 구역에 둔다."""
    cards: dict[object, list[dict]] = {}
    for index, item in enumerate([*documents, *terms]):
        cards.setdefault(term_number(item) or index, []).append(item)
    sections: dict[str, list[list[dict]]] = {status: [] for status in STATUS_ORDER}
    for card in cards.values():
        worst = min((s["status"] for s in card), key=STATUS_ORDER.index)
        sections[worst].append(card)
    return sections
