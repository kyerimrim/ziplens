"""결과의 삭제, 유지, 승인 자동 제거 (RPT-01 R8, R9)."""

import pytest
from streamlit.testing.v1 import AppTest

from frontend.tests.result_samples import HOLD, analyzed, keys, response, signal
from frontend.tests.samples import Backend, open_app, upload, widget

STALE = "확인이나 승인을 바꾸기 전의 결과입니다. 다시 분석해야 반영됩니다."
BLOCKED = "외부 전송 승인이 적용되지 않은 조건에서 분석한 결과입니다."


def _blocked() -> dict:
    item = signal("TERM_LLM", "contract.special_terms", HOLD, code="EXTERNAL_BLOCKED")
    return response(terms=[item])


def _notes(app: AppTest) -> str:
    return " ".join(e.value for e in [*app.warning, *app.info])


def _back(app: AppTest) -> AppTest:
    return app.button(key="back").click().run()


def _show(app: AppTest) -> AppTest:
    return app.button(key="show_result").click().run()


def _edit(app: AppTest, what: str) -> None:
    if what == "deposit":
        widget(app, "number_input", "contract.deposit").set_value(5).run()
    elif what == "term":
        widget(app, "button", "delterm:0").click().run()
    elif what == "phrases":
        widget(app, "text_area", "phrases").set_value("문구").run()
    else:
        upload(app, "registry")


@pytest.mark.parametrize("what", ["deposit", "term", "phrases", "extract"])
@pytest.mark.parametrize("fails", [False, True])
def test_rpt01_ac9_value_change_drops_result(
    backend: Backend, what: str, fails: bool
) -> None:
    """값을 고치거나 다시 추출하면 결과를 지우고 입력 취소로도 되살리지 않는다."""
    # given
    app = _back(analyzed())
    if fails:
        backend.failures.append("검증 실패")

    # when
    _edit(app, what)
    if "cancel" in keys(app):
        app.button(key="cancel").click().run()

    # then
    assert "result" not in app.session_state
    assert "show_result" not in keys(app)


@pytest.mark.parametrize("what", ["confirm", "approve"])
def test_rpt01_ac10_mark_change_keeps_result_as_stale(
    backend: Backend, what: str
) -> None:
    """확인이나 승인만 바꾸면 다시 분석해 성공할 때까지 안내한다."""
    # given
    backend.response = response()
    app = _back(analyzed())

    # when
    if what == "confirm":
        widget(app, "checkbox", "confirm:contract.deposit").check().run()
    else:
        app.button(key="approve").click().run()
    _show(app)

    # then
    assert app.session_state["result"] == response()
    assert STALE in _notes(app)

    # when
    backend.analyze_errors = ["실패"]
    analyzed(app)

    # then
    assert STALE in _notes(app)
    assert app.session_state["result"] == response()

    # when
    backend.response = response(terms=[signal("TERMS", "contract")])
    analyzed(app)

    # then
    assert STALE not in _notes(app)
    assert app.session_state["result"] == backend.response


def test_rpt01_ac11_blocked_approval_is_replaced_by_new_preview(
    backend: Backend,
) -> None:
    """차단된 승인은 지우고 미리보기를 새로 받으며 결과는 최신으로 둔다."""
    # given
    app = open_app("contract")
    app.button(key="approve").click().run()
    backend.response = _blocked()
    reviews = len(backend.reviews)

    # when
    analyzed(app)

    # then
    assert len(backend.reviews) == reviews + 1
    assert "approval" not in backend.reviews[-1]
    assert "approval" not in app.session_state
    assert app.session_state["view"]["preview"]
    assert BLOCKED in _notes(app) and STALE not in _notes(app)

    # when
    _show(_back(app).button(key="approve").click().run())

    # then
    assert STALE in _notes(app)

    # when
    backend.analyze_errors = ["실패"]
    analyzed(app)

    # then
    assert STALE in _notes(app) and BLOCKED in _notes(app)

    # when
    backend.response = response()
    analyzed(app)

    # then
    assert app.session_state["result"] == response()
    assert STALE not in _notes(app) and BLOCKED not in _notes(app)


def test_rpt01_ac11_unapproved_block_does_not_review(backend: Backend) -> None:
    """승인 없이 차단된 결과는 /review를 다시 호출하지 않는다."""
    # given
    app = open_app("contract")
    backend.response = _blocked()
    reviews = len(backend.reviews)

    # when
    analyzed(app)

    # then
    assert BLOCKED in _notes(app)
    assert len(backend.reviews) == reviews


def test_rpt01_ac11_failed_auto_review_can_be_retried(backend: Backend) -> None:
    """자동 /review가 실패하면 다시 시도할 수 있고 결과는 최신으로 남는다."""
    # given
    app = open_app("contract")
    app.button(key="approve").click().run()
    backend.response = _blocked()
    backend.failures.append("검증 실패")

    # when
    analyzed(app)

    # then
    assert "approval" not in app.session_state
    assert "retry" in keys(app)

    # when
    app.button(key="retry").click().run()

    # then
    assert app.session_state["result"] == _blocked()
    assert "retry" not in keys(app)
    assert STALE not in _notes(app)
