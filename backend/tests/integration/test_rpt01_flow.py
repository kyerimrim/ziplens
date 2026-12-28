"""결과 화면과 실제 백엔드를 잇는 흐름 (RPT-01). AC21만 실제 DB를 읽는다."""

import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from backend.analysis.check.rights import RIGHT_RULES
from backend.analysis.terms import checker, rules
from backend.main import app as backend_app
from backend.tests.analysis.contract_samples import realtor_form_pages
from backend.tests.analysis.helpers import make_pdf
from backend.tests.analysis.terms_samples import RENEWAL, FakeClient, FakeLaws
from backend.tests.document.review_samples import registry_pdf
from frontend import api, cards
from frontend.tests.result_samples import all_text, analyzed
from frontend.tests.samples import open_app, widget

PII = ("800101-2", "900202-1", "010-1234-5678", "010-9876-5432")


def test_rpt01_ac15_every_rule_has_a_name() -> None:
    """백엔드의 모든 rule_id에 한국어 점검 이름이 있다."""
    # given
    expected = {"ADDRESS", "OWNER", "IDENTITY", "ISSUED_DATE", "TERMS", "TERM_LLM"}

    # when
    expected |= {rule_id for rule_id, _ in RIGHT_RULES} | set(rules.ARTICLES)

    # then
    assert set(cards.RULE_NAMES) == expected


def _contract_pdf() -> bytes:
    """갱신요구권을 포기하는 특약이 있는 가상 계약서를 만든다."""
    lines = realtor_form_pages()[0]
    end = lines.index("2. 도배와 장판은 임대인이 새로 한다.") + 1
    return make_pdf([[*lines[:end], f"3. {RENEWAL}", *lines[end:]]])


def _screen(monkeypatch: pytest.MonkeyPatch, llm: FakeClient) -> AppTest:
    """실제 백엔드에 연결한 화면에 두 문서를 올린다."""
    monkeypatch.setattr(api, "_client", lambda: TestClient(backend_app))
    monkeypatch.setattr(checker, "get_client", lambda: llm)
    screen = open_app()
    screen.file_uploader[0].upload("c.pdf", _contract_pdf(), "application/pdf")
    screen.file_uploader[1].upload("r.pdf", registry_pdf(), "application/pdf")
    screen.button(key="extract").click().run()
    assert not screen.error
    return screen


def _renewal_card(screen: AppTest) -> list[dict]:
    """'확인 필요' 구역에서 갱신요구권 특약의 카드를 찾는다."""
    result = screen.session_state["result"]
    sections = cards.group(result["documents"]["signals"], result["term_signals"])
    return next(
        card
        for card in sections[cards.CHECK]
        if "TERM_RENEWAL" in [s["rule_id"] for s in card]
    )


def test_rpt01_ac20_screen_to_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """올리고 확인하고 승인해 분석하면 위험 특약과 근저당권이 확인 필요에 있다."""
    # given
    FakeLaws(monkeypatch)
    screen = _screen(monkeypatch, FakeClient())
    status = "confirm:registry.mortgages.value.0.status"
    widget(screen, "checkbox", status).check().run()
    screen.button(key="approve").click().run()

    # when
    analyzed(screen)

    # then
    assert not screen.error
    assert _renewal_card(screen)
    result = screen.session_state["result"]
    sections = cards.group(result["documents"]["signals"], [])
    assert "MORTGAGE" in [c[0]["rule_id"] for c in sections[cards.CHECK]]
    text = all_text(screen)
    assert RENEWAL in text
    assert not any(value in text for value in PII)


@pytest.mark.integration
def test_rpt01_ac21_real_law_db(monkeypatch: pytest.MonkeyPatch) -> None:
    """승인하지 않아도 적재된 법령의 조문과 시행일, 출처가 보인다."""
    # given
    llm = FakeClient()
    screen = _screen(monkeypatch, llm)

    # when
    analyzed(screen)

    # then
    renewal = next(s for s in _renewal_card(screen) if s["rule_id"] == "TERM_RENEWAL")
    found = {(a["law_name"], a["article_number"]) for a in renewal["articles"]}
    assert found == set(rules.ARTICLES["TERM_RENEWAL"])
    text = all_text(screen)
    for article in renewal["articles"]:
        assert f"시행일 {article['effective_date']}" in text
    urls = [link.proto.url for link in screen.get("link_button")]
    assert {a["source_url"] for a in renewal["articles"]} <= set(urls)
    assert llm.contents == []
