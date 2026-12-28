"""카드, 안내, 근거, 조문, 날짜 (RPT-01 R11~R21)."""

import pytest
from streamlit.testing.v1 import AppTest

from frontend import cards
from frontend.tests.result_samples import (
    CHECK,
    HOLD,
    NONE,
    all_text,
    analyzed,
    article,
    documents,
    evidence,
    response,
    signal,
    term,
)
from frontend.tests.samples import Backend, open_app

NOTICES = (
    "개수는 위험도나 사기 확률이 아닙니다.",
    "'확인 필요'는 다시 확인하라는 뜻이며 위법이나 무효라는 뜻이 아닙니다.",
    "계약에 문제가 없다는 보장이 아닙니다.",
    "법률 자문이 아닙니다.",
)
ADDRESS = signal("ADDRESS", "contract.property_address", NONE)
MORTGAGE = signal("MORTGAGE", "registry.mortgages[mortgage-1]", CHECK)


def _mixed() -> dict:
    shared = [article()]
    return response(
        [ADDRESS, MORTGAGE],
        [
            term(1, "TERM_LLM", NONE),
            term(2, "TERM_RENEWAL", CHECK, articles=shared),
            term(2, "TERM_LLM", HOLD, articles=shared),
            term(3, "TERM_LLM", HOLD),
        ],
    )


def _order(app: AppTest) -> list[str]:
    """카드 제목과 구역 제목을 화면 순서로 모은다."""
    found = []

    def walk(node) -> None:
        kind = type(node).__name__
        if kind == "Subheader":
            found.append(node.value)
        elif kind == "Expander" and node.label.startswith(NONE):
            found.append(NONE)
        elif kind == "Markdown" and node.value.startswith("**카드"):
            found.append("card")
        elif kind == "Text" and node.value.startswith("대상: "):
            found.append(node.value.removeprefix("대상: "))
        for child in getattr(node, "children", {}).values():
            walk(child)

    walk(app._tree)
    return found


def test_rpt01_ac13_cards_are_grouped_by_status(backend: Backend) -> None:
    """특약 신호를 합쳐 가장 주의가 필요한 구역에 두고 신호는 바꾸지 않는다."""
    # given
    backend.response = _mixed()

    # when
    app = analyzed()

    # then
    assert [x for x in _order(app) if x not in ("card", "점검 결과")] == [
        f"{CHECK} 2건",
        "근저당권·저당권 mortgage-1",
        "특약 2",
        f"{HOLD} 1건",
        "특약 3",
        NONE,
        "임차주택 소재지",
        "특약 1",
    ]
    text = all_text(app)
    assert text.count("특약 문장 2") == 1
    for part in ("특약 AI 점검", "TERM_RENEWAL 확인 필요 사유", "TERM_LLM 점검 보류"):
        assert part in text
    assert cards.RULE_NAMES["TERM_RENEWAL"] in text
    assert text.count("제6조의3 가상 제목") == 2
    assert app.session_state["result"] == backend.response
    none = next(e for e in app.expander if e.label.startswith(NONE))
    assert not none.proto.expanded


def test_rpt01_ac13_listing_and_block_cards_stay_separate() -> None:
    """특약 목록과 전송 차단 신호는 합치지 않는다."""
    # given
    items = [
        signal("TERMS", "contract.special_terms", HOLD),
        signal("TERM_LLM", "contract.special_terms", HOLD),
    ]

    # when
    grouped = cards.group([], items)

    # then
    assert grouped[HOLD] == [[items[0]], [items[1]]]


@pytest.mark.parametrize(
    ("result", "counts"),
    [
        (_mixed(), (2, 1, 2)),
        (response([ADDRESS], [term(1, "TERM_LLM", NONE)]), (0, 0, 2)),
    ],
)
def test_rpt01_ac14_counts_and_notices(backend: Backend, result, counts) -> None:
    """카드 수와 안내를 보여 주고 '안전'이라는 말을 쓰지 않는다."""
    # given
    backend.response = result

    # when
    app = analyzed()

    # then
    text = all_text(app)
    summary = f"{CHECK} {counts[0]}건 · {HOLD} {counts[1]}건 · {NONE} {counts[2]}건"
    assert summary in text
    for notice in NOTICES:
        assert notice in text
    assert "안전" not in text
    assert not app.success


def test_rpt01_ac14_source_words_are_not_changed(backend: Backend) -> None:
    """문서와 조문의 '안전'은 그대로 보여 준다."""
    # given
    written = ["안전 특약", "안전 소재지 원문", "안전 조문"]
    item = signal(
        "ADDRESS",
        "contract.property_address",
        NONE,
        [evidence("contract.property_address", "가상로 1", source=written[1])],
        articles=[article(text=written[2])],
    )
    backend.response = response([item], [term(1, "TERM_LLM", NONE, written[0])])

    # when
    app = analyzed()

    # then
    text = all_text(app)
    for part in written:
        assert part in text
        text = text.replace(part, "")
    assert "안전" not in text


def test_rpt01_ac15_evidence_and_cancelled_rights(backend: Backend) -> None:
    """값의 모양, 미확인 표시, 말소된 권리를 검토 화면의 ID로 보여 준다."""
    # given
    path = "registry.mortgages[mortgage-1]"
    item = signal(
        "MORTGAGE",
        path,
        CHECK,
        [
            evidence(f"{path}.status", "ACTIVE"),
            evidence(f"{path}.kind", "근저당권", False),
            evidence(f"{path}.partially_cancelled", "false"),
            evidence(f"{path}.max_claim_amount", "120000000"),
            evidence("contract.deposit", None),
        ],
    )
    backend.response = response([item])
    backend.response["documents"]["cancelled_rights"] = [
        "registry.gapgu_restrictions[gapgu-1]"
    ]

    # when
    app = analyzed()

    # then
    lines = [t.value for t in app.text]
    assert [x for x in lines if "미확인" in x] == [
        "근저당권·저당권 mortgage-1 종류: 근저당권 (미확인)",
        "가압류 · 순위번호 2 · gapgu-1 (미확인)",
    ]
    assert "근저당권·저당권 mortgage-1 채권최고액: 120,000,000원" in lines
    assert "근저당권·저당권 mortgage-1 상태: 유효(ACTIVE)" in lines
    assert "근저당권·저당권 mortgage-1 일부 말소: 아니요" in lines
    assert "보증금: 값 없음" in lines
    text = all_text(app)
    assert "말소된 권리(판정에서 제외)" in text
    assert f"{CHECK} 1건 · {HOLD} 0건 · {NONE} 0건" in text


def test_rpt01_ac15_list_evidence_has_no_value(backend: Backend) -> None:
    """목록 근거에는 값을 적지 않는다."""
    # given
    item = signal(
        "TERMS",
        "contract.special_terms",
        HOLD,
        [evidence("contract.special_terms", None, False)],
    )
    backend.response = response(terms=[item])

    # when
    app = analyzed()

    # then
    assert "특약 (미확인)" in [t.value for t in app.text]
    assert "값 없음" not in all_text(app)


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        ("number_input", "contract.deposit"),
        ("number_input", "contract.monthly_rent"),
        ("date_input", "contract.start_date"),
        ("date_input", "contract.end_date"),
        ("date_input", "contract.contract_date"),
        ("text_input", "contract.property_address"),
        ("text_input", "registry.property_address"),
        ("text_input", "registry.road_address"),
        ("date_input", "registry.issued_date"),
    ],
)
def test_rpt01_ac15_names_follow_review_screen(
    backend: Backend, kind: str, name: str
) -> None:
    """근거의 이름이 검토 화면의 항목 이름과 같다."""
    # given
    app = open_app("contract", "registry")

    # when
    widgets = [w for w in getattr(app, kind) if w.key.endswith(f":{name}")]

    # then
    label = widgets[0].label.removesuffix(" (신뢰도 낮음)")
    assert cards.label(name) == label.removesuffix("(원)")


def test_rpt01_ac17_articles_and_plain_text(backend: Backend) -> None:
    """조문 정보와 'AI 설명'을 보여 주고 마크다운과 HTML을 해석하지 않는다."""
    # given
    marks = ["![x](http://example.com/a.png)", "<b>글</b>"]
    written = " ".join(marks)
    item = term(
        1, "TERM_LLM", CHECK, written, articles=[article()], explanation=written
    )
    backend.response = response(terms=[item])

    # when
    app = analyzed()

    # then
    text = all_text(app)
    for part in (
        "주택임대차보호법 제6조의3 가상 제목",
        "시행일 2026-01-02",
        "수집일 2026-12-20",
        "AI 설명",
    ):
        assert part in text
    link = app.get("link_button")[0].proto
    assert link.url == "https://example.invalid/law"
    body = next(e for e in app.expander if e.label == "조문 원문")
    assert not body.proto.expanded
    assert [t.value for t in body.text] == ["조문 원문 글"]
    assert [t.value for t in app.text].count(written) == 2
    others = [e.value for k in ("markdown", "caption") for e in getattr(app, k)]
    assert not any(m in o for m in marks for o in others)


@pytest.mark.parametrize(
    ("issued", "elapsed", "shown"),
    [
        ("2026-12-29", 0, "경과 일수: 0일"),
        ("2026-12-28", 1, "경과 일수: 1일"),
        ("2026-12-30", None, "경과 일수를 계산하지 않았습니다"),
        (None, None, "등기부 발급일: 값 없음"),
    ],
)
def test_rpt01_ac18_dates_and_unreadable_pages(
    backend: Backend, issued, elapsed, shown: str
) -> None:
    """응답의 날짜를 그대로 보여 주고 부분 추출을 알린다."""
    # given
    backend.response = response()
    backend.response["documents"] = documents(issued_date=issued, elapsed_days=elapsed)

    # when
    app = analyzed()

    # then
    text = all_text(app)
    assert "분석 기준일: 2026-12-29" in text
    assert shown in text
    if issued:
        assert f"등기부 발급일: {issued}" in text
    assert "읽지 못한 페이지: 2페이지" in text


@pytest.mark.parametrize(
    ("missing", "warning"),
    [
        ("documents", "문서 대조를 하지 못했습니다. 다시 분석해 주세요."),
        ("term_signals", "특약 점검을 하지 못했습니다. 다시 분석해 주세요."),
    ],
)
def test_rpt01_ac19_failed_check_is_announced(
    backend: Backend, missing: str, warning: str
) -> None:
    """실패한 점검을 알리고 다른 쪽의 카드를 보여 준다."""
    # given
    backend.response = response([MORTGAGE], [term(1, "TERM_LLM", CHECK)])
    backend.response[missing] = None

    # when
    app = analyzed()

    # then
    text = all_text(app)
    assert warning in [w.value for w in app.warning]
    assert "카드 수에 빠져" in text
    assert f"{CHECK} 1건" in text
    if missing == "documents":
        assert "분석 기준일, 등기부 발급일, 경과 일수, 말소된 권리를" in text
        assert "2026-12-28" not in text
