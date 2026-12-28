"""특약 규칙 8개의 라벨 자료와 검증."""

import time

import pytest

from backend.analysis.terms import rules

LABELS = {
    "TERM_REGISTRATION": (
        [
            "임차인은 전입신고를 하지 않기로 한다.",
            "임차인은 잔금 지급 다음 날 이후에 전입신고를 한다.",
            "임차인의 확정일자 부여는 금지한다.",
            "주민등록 이전은 임대인의 대출 실행 후로 미룬다.",
        ],
        [
            "임대인은 임차인의 전입신고에 협조한다.",
            "임차인은 입주 즉시 전입신고를 한다.",
            "임차인이 확정일자를 받는 것을 허용한다.",
            "임대인은 임차인의 전입신고를 방해하지 않는다.",
        ],
    ),
    "TERM_DEPOSIT_RETURN": (
        [
            "보증금은 새로운 임차인이 입주한 후에 반환한다.",
            "임대인은 주택이 매매된 뒤 보증금을 돌려준다.",
            "보증금 반환은 다음 세입자의 보증금을 받아 지급한다.",
            "임대인은 대출을 받아야 전세금을 반환한다.",
        ],
        [
            "보증금은 계약 종료일에 반환한다.",
            "임대인은 퇴거와 동시에 보증금을 돌려준다.",
            "임차인은 전세대출을 받아 보증금을 지급한다.",
        ],
    ),
    "TERM_RENEWAL": (
        [
            "임차인은 계약갱신요구권을 행사하지 않기로 한다.",
            "임차인은 갱신요구권을 포기한다.",
            "임차인은 계약 갱신을 요구할 수 없다.",
        ],
        [
            "계약갱신요구권은 만료 6개월 전부터 2개월 전까지 행사한다.",
            "임차인은 갱신요구권을 행사할 수 있다.",
            "임대인은 임차인의 갱신 요구권 행사를 보장한다.",
        ],
    ),
    "TERM_PERIOD": (
        [
            "임차인은 2년의 임대차기간을 주장하지 않는다.",
            "임차인은 2년의 임대차 기간을 주장할 수 없다.",
            "임차인은 법정 임대차기간 2년의 보장을 포기한다.",
        ],
        [
            "임대차기간은 1년으로 한다.",
            "임대차기간은 2년으로 한다.",
            "임차인은 2년의 기간을 주장할 수 있다.",
        ],
    ),
    "TERM_RENT_INCREASE": (
        [
            "임대인은 언제든지 월세를 인상할 수 있다.",
            "갱신 시 보증금을 10% 증액한다.",
            "차임은 임대인이 임의로 올릴 수 있다.",
            "1년 뒤 월세를 8퍼센트 올린다.",
        ],
        [
            "차임 증액은 5% 이내로 한다.",
            "연체이자는 연 12%로 한다.",
            "월세는 매월 25일에 지급한다.",
        ],
    ),
    "TERM_TERMINATION": (
        [
            "차임을 1회라도 연체하면 임대인은 계약을 즉시 해지할 수 있다.",
            "월세가 하루라도 밀리면 퇴거한다.",
            "차임 연체 시 임대인은 바로 해지한다.",
        ],
        [
            "차임 연체액이 2기에 달하면 해지할 수 있다.",
            "월세를 2개월 이상 연체하면 계약을 해지한다.",
            "차임을 연체하면 연 12%의 이자를 낸다.",
        ],
    ),
    "TERM_REPAIR": (
        [
            "모든 수리비는 임차인이 부담한다.",
            "주택의 수선은 원인과 관계없이 임차인이 책임진다.",
            "수리비는 임차인이 부담한다.",
        ],
        [
            "임차인의 고의 또는 과실로 인한 파손은 임차인이 수리한다.",
            "전구 등 소모품의 수리는 임차인이 모두 부담한다.",
            "주요 설비의 수리는 임대인이 부담한다.",
        ],
    ),
    "TERM_REIMBURSEMENT": (
        [
            "임차인은 필요비와 유익비의 상환을 청구하지 않는다.",
            "임차인은 유익비 상환청구권을 포기한다.",
            "임차인은 부속물매수를 청구할 수 없다.",
        ],
        [
            "임대인은 임차인이 지출한 필요비를 상환한다.",
            "임대인은 부속물을 매수한다.",
            "임차인은 유익비 상환을 청구할 수 있다.",
        ],
    ),
}
CASES = [
    (rule_id, text, found)
    for rule_id, pair in LABELS.items()
    for texts, found in zip(pair, (True, False))
    for text in texts
]


def _fullwidth(text: str) -> str:
    """영문·숫자·기호를 전각으로 바꾸고 공백을 늘린다."""
    wide = {c: c + 0xFEE0 for c in range(0x21, 0x7F) if c not in (0x2E, 0x3B)}
    return text.translate(wide).replace(" ", "  ")


@pytest.mark.parametrize(("rule_id", "text", "found"), CASES)
def test_anl04_ac3_rule_labels(rule_id: str, text: str, found: bool) -> None:
    """라벨과 같고 공백·전각 문자를 바꿔도 같다."""
    # when
    results = [rules.match(value) for value in (text, _fullwidth(text))]

    # then
    assert results == [[rule_id] if found else []] * 2


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("차임을 5% 증액한다.", []),
        ("차임을 5.1% 증액한다.", ["TERM_RENT_INCREASE"]),
        ("차임을 10분의 1 증액한다.", ["TERM_RENT_INCREASE"]),
        ("연체이자는 연 12%로 한다.", []),
        ("임대인은 전입신고를 제한하지 않는다.", []),
        ("임차인은 갱신요구권을 포기하지 않는다.", []),
    ],
)
def test_anl04_ac4_ratio_and_negation(text: str, expected: list[str]) -> None:
    """5%는 넘지 않은 것이고 부정한 제한은 해당하지 않는다."""
    # when / then
    assert rules.match(text) == expected


def test_anl04_ac5_two_rules_in_table_order_and_same_sentence() -> None:
    """두 규칙은 표의 순서이고, 대상과 제한이 다른 문장이면 해당하지 않는다."""
    # when
    both = rules.match("갱신요구권을 포기하고 전입신고를 하지 않기로 한다.")
    apart = rules.match("전입신고는 임차인이 한다. 흡연은 금지한다.")

    # then
    assert both == ["TERM_REGISTRATION", "TERM_RENEWAL"]
    assert apart == []


def test_anl04_ac3_long_input_is_fast() -> None:
    """긴 반복 입력도 1초 안에 끝난다."""
    # given
    text = "전입 보증금 갱신요구 2년 차임 인상 수리 필요비 " * 700

    # when
    started = time.perf_counter()
    rules.match(text[:20_000])

    # then
    assert time.perf_counter() - started < 1
