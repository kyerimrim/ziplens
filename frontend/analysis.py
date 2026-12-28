"""분석의 시작과 응답의 반영, 화면 전환 (R5~R7, R9, R22).

job(session["analysis"]): 이번 분석의 식별값, 요청, 작업 스레드의 Future
"""

import logging
import secrets
import threading
from concurrent import futures

import streamlit as st

from frontend import api, state

logger = logging.getLogger(__name__)

POLL_SECONDS = 0.5


def showing_result() -> bool:
    return st.session_state.get("screen") == "result" and "result" in st.session_state


@state.safe
def show_result() -> None:
    """결과 화면을 연다. 회차를 올려 '원문보기'를 끈 상태로 시작한다."""
    session = st.session_state
    session["screen"] = "result"
    session["result_round"] = session.get("result_round", 0) + 1


@state.safe
def show_review() -> None:
    st.session_state["screen"] = "review"


@state.safe
def start() -> None:
    """요청만 세션에 둔다. 콜백에서 호출하면 '모두 지우기'가 막힌다."""
    session = st.session_state
    if "analysis" in session or not state.can_analyze():
        return
    session["error"] = None
    session["analysis"] = {
        "id": secrets.token_hex(16),
        "body": {**session["body"], "approval": session.get("approval")},
        "future": None,
    }


def _blocked(response: dict) -> bool:
    return any(
        s["reason_code"] == "EXTERNAL_BLOCKED" for s in response["term_signals"] or []
    )


def _work(body: dict, future: futures.Future) -> None:
    """작업 스레드. 세션을 읽거나 쓰지 않는다."""
    try:
        response = api.analyze(body)
        review = None
        # 승인을 보냈는데 차단됐으면 새 미리보기를 받는다 (R9).
        if body["approval"] and _blocked(response):
            try:
                review = api.review(_review_body(body))
            except api.ApiError as error:
                review = error
        future.set_result((response, review))
    except BaseException as error:  # noqa: BLE001
        future.set_exception(error)


def _review_body(body: dict) -> dict:
    return {k: v for k, v in body.items() if k != "approval"}


def wait_for(future: futures.Future) -> None:
    """세션을 읽으며 기다린다. 초기화되거나 끊기면 이 실행이 바로 멈춘다."""
    while not future.done():
        futures.wait([future], timeout=POLL_SECONDS)
        st.session_state.get("analysis")


def finish() -> None:
    """작업 스레드를 시작하거나 이어서 기다린 뒤 반영한다."""
    job = st.session_state["analysis"]
    if job["future"] is None:
        job["future"] = futures.Future()
        threading.Thread(
            target=_work, args=(job["body"], job["future"]), daemon=True
        ).start()
    run_id, future = job["id"], job["future"]
    wait_for(future)
    _apply(run_id, future)


def _apply(run_id: str, future: futures.Future) -> None:
    """식별값이 같을 때만 반영한다 (R22)."""
    session = st.session_state
    job = session.get("analysis")
    if not job or job["id"] != run_id:
        return
    del session["analysis"]
    try:
        response, review = future.result()
    except api.ApiError as error:
        session["error"] = error.message
        return
    except Exception:  # noqa: BLE001
        logger.error("분석 요청을 처리하지 못했습니다.")
        session["error"] = state.FAILED
        return
    session["result"] = response
    session.pop("stale", None)
    show_result()
    session["purged"] = {
        *session.get("purged", ()),
        *session.get("review_documents", {}),
    }
    session["review_documents"] = {}
    if review is None:
        return
    session.pop("approval", None)
    body = _review_body(job["body"])
    if isinstance(review, api.ApiError):
        state.apply_review_error(body, review.message)
    else:
        state.apply_review(body, review)
