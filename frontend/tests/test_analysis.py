"""분석의 시작, 진행, 전환, 실패, 늦은 응답 (RPT-01)."""

import copy
from collections.abc import Callable
from concurrent import futures

import pytest
import streamlit as st

from frontend import api, state
from frontend.tests.result_samples import analyzed, keys, response
from frontend.tests.samples import Backend, open_app, screen_text, widget

PENDING = [{"path": "contract.deposit", "reason": "unconfirmed"}]


def _infos(app) -> str:
    return " ".join(i.value for i in app.info)


def test_rpt01_ac6_button_needs_verified_values(backend: Backend) -> None:
    """검증된 값이 있고 미검증 입력이 없을 때만 분석할 수 있다."""
    # given
    empty = open_app()
    draft = open_app("contract")
    backend.failures.append("실패")
    widget(draft, "text_input", "contract.property_address").set_value("x").run()
    ready = open_app("contract")

    # then
    assert empty.button(key="analyze").disabled
    assert draft.button(key="analyze").disabled
    assert not ready.button(key="analyze").disabled


@pytest.mark.parametrize("approve", [False, True])
def test_rpt01_ac6_pending_and_unapproved_are_announced(
    backend: Backend, approve: bool
) -> None:
    """보류 개수와 규칙 점검만 한다는 안내를 보여 주고 그래도 분석한다."""
    # given
    backend.pending = PENDING * 2
    app = open_app("contract")
    if approve:
        app.button(key="approve").click().run()
    notes = _infos(app) + screen_text(app)

    # when
    analyzed(app)

    # then
    assert "2개" in notes and "점검 보류" in notes
    assert ("규칙 점검만" in notes) is not approve
    sent = backend.analyses[0]["approval"]
    assert sent == (app.session_state["view"]["preview"] if approve else None)


def test_rpt01_ac7_progress_screen_has_only_clear(
    backend: Backend, monkeypatch: pytest.MonkeyPatch
) -> None:
    """분석 중에는 안내와 '모두 지우기'만 있고 요청은 1회다."""
    # given
    app = open_app("contract", "registry")

    def stop(future: futures.Future) -> None:
        future.result()
        st.stop()

    monkeypatch.setattr("frontend.analysis.wait_for", stop)

    # when
    app.button(key="analyze").click().run()

    # then
    assert keys(app) == ["clear"]
    for kind in ("text_input", "number_input", "text_area", "checkbox", "toggle"):
        assert not getattr(app, kind), kind
    assert not app.file_uploader
    assert "3분" in _infos(app)
    assert len(backend.analyses) == 1


def test_rpt01_ac8_success_switches_to_result(backend: Backend) -> None:
    """결과로 바꾸고 검토용 텍스트만 지우며 화면을 오가도 값이 그대로다."""
    # given
    app = open_app("contract", "registry")
    widget(app, "checkbox", "confirm:contract.deposit").check().run()
    app.button(key="approve").click().run()
    body = copy.deepcopy(app.session_state["body"])
    approval = app.session_state["approval"]

    # when
    analyzed(app)

    # then
    assert not app.number_input
    assert app.session_state["review_documents"] == {}
    assert app.session_state["body"] == body
    assert app.session_state["approval"] == approval

    # when
    app.button(key="back").click().run()

    # then
    assert widget(app, "checkbox", "confirm:contract.deposit").value
    assert widget(app, "number_input", "contract.deposit").value == 100
    assert "원본과 대조" in _infos(app)

    # when
    app.button(key="show_result").click().run()

    # then
    assert "back" in keys(app)
    assert app.session_state["result"] == backend.response
    assert len(backend.analyses) == 1


def test_rpt01_ac8_partial_success_also_drops_review_text(backend: Backend) -> None:
    """한쪽 점검만 성공해도 검토용 텍스트를 지운다."""
    # given
    backend.response = {"documents": None, "term_signals": []}

    # when
    app = analyzed()

    # then
    assert app.session_state["review_documents"] == {}


def test_rpt01_ac12_clear_removes_result(backend: Backend) -> None:
    """'모두 지우기'는 결과를 지우고 처음 화면을 보여 준다."""
    # given
    app = analyzed()

    # when
    app.button(key="clear").click().run()

    # then
    assert "result" not in app.session_state
    assert len(app.file_uploader) == 2
    assert not app.header


@pytest.mark.parametrize("message", [api.UNREACHABLE, "400 안내", "500 안내"])
def test_rpt01_ac19_failure_keeps_review_screen(backend: Backend, message: str) -> None:
    """실패하면 값, 승인, 검토용 텍스트를 두고 검토 화면에 오류를 보여 준다."""
    # given
    app = open_app("contract")
    app.button(key="approve").click().run()
    before = [
        copy.deepcopy(app.session_state[k])
        for k in ("body", "approval", "review_documents")
    ]
    backend.analyze_errors = [message]

    # when
    analyzed(app)

    # then
    assert [e.value for e in app.error] == [message]
    assert [
        app.session_state[k] for k in ("body", "approval", "review_documents")
    ] == before
    assert app.number_input
    assert not app.button(key="analyze").disabled


def test_rpt01_ac19_failed_retry_keeps_result(backend: Backend) -> None:
    """결과 화면에서 다시 분석하다 실패하면 기존 결과와 오류를 보여 준다."""
    # given
    backend.response = response()
    app = analyzed()
    backend.analyze_errors = ["500 안내"]

    # when
    analyzed(app)

    # then
    assert [e.value for e in app.error] == ["500 안내"]
    assert app.session_state["result"] == response()
    assert "back" in keys(app)


def _late(monkeypatch: pytest.MonkeyPatch, change: Callable[[], None]) -> None:
    """응답이 도착하기 직전에 세션을 바꾼다."""

    def wait(future: futures.Future) -> None:
        futures.wait([future])
        change()

    monkeypatch.setattr("frontend.analysis.wait_for", wait)


def _blocked() -> dict:
    """외부 전송이 차단된 응답."""
    from frontend.tests.result_samples import HOLD, signal

    item = signal("TERM_LLM", "contract.special_terms", HOLD, code="EXTERNAL_BLOCKED")
    return response(terms=[item])


@pytest.mark.parametrize("kind", ["success", "error", "review"])
def test_rpt01_ac22_late_response_after_clear(
    backend: Backend, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """지운 뒤 도착한 응답은 버린다."""
    # given
    app = open_app("contract")
    app.button(key="approve").click().run()
    if kind == "error":
        backend.analyze_errors = ["늦은 오류"]
    if kind == "review":
        backend.response = _blocked()
    _late(monkeypatch, state.clear_all)

    # when
    app.button(key="analyze").click().run()

    # then
    for name in ("result", "body", "approval", "review_documents", "error"):
        assert name not in app.session_state
    assert not app.error
    assert len(app.file_uploader) == 2
    assert not app.header


@pytest.mark.parametrize("kind", ["success", "error", "review"])
def test_rpt01_ac22_late_response_keeps_newer_data(
    backend: Backend, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """이전 응답은 새 문서의 값, 검토용 텍스트, 승인, 결과를 덮어쓰지 않는다."""
    # given
    app = open_app("contract")
    app.button(key="approve").click().run()
    if kind == "error":
        backend.analyze_errors = ["늦은 오류"]
    if kind == "review":
        backend.response = _blocked()
    kept = {}
    names = ("body", "review_documents", "approval", "result")

    def replace() -> None:
        session = st.session_state
        del session["analysis"]
        session["result"] = response()
        for name in names:
            kept[name] = copy.deepcopy(session[name])

    _late(monkeypatch, replace)

    # when
    app.button(key="analyze").click().run()

    # then
    assert {name: app.session_state[name] for name in names} == kept
    assert not app.error
