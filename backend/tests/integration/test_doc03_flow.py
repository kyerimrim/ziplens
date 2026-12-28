"""화면과 실제 백엔드를 잇는 흐름. OCR·LLM·DB를 쓰지 않아 기본 실행에 포함한다."""

import pytest
from fastapi.testclient import TestClient

from backend.document.review import service
from backend.document.review.schemas import AnalyzeRequest
from backend.main import app as backend_app
from backend.tests.document.review_samples import contract_pdf, registry_pdf
from frontend import api
from frontend.tests.samples import open_app, widget


def test_doc03_ac20_screen_to_analysis(monkeypatch: pytest.MonkeyPatch) -> None:
    """올리고 고치고 확인한 뒤 승인하면 분석 준비가 그 특약을 돌려준다."""
    # given
    monkeypatch.setattr(api, "_client", lambda: TestClient(backend_app))
    screen = open_app()
    screen.file_uploader[0].upload("c.pdf", contract_pdf(), "application/pdf")
    screen.file_uploader[1].upload("r.pdf", registry_pdf(), "application/pdf")
    screen.button(key="extract").click().run()
    assert not screen.error

    # when
    widget(screen, "number_input", "contract.deposit").set_value(120_000_000).run()
    widget(screen, "checkbox", "confirm:contract.deposit").check().run()
    screen.button(key="approve").click().run()
    approval = screen.session_state["approval"]
    result = service.prepare_analysis(
        AnalyzeRequest.model_validate(
            {**screen.session_state["body"], "approval": approval}
        )
    )

    # then
    assert not screen.error
    assert [t.model_dump() for t in result.approved_terms] == approval["terms"]
    assert result.contract.deposit.value == 120_000_000
    assert "contract.deposit" not in {p.path for p in result.pending_fields}
    assert result.identity_matches[0].result == "일치"
