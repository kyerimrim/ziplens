"""화면 세션의 검증된 값, 미검증 입력, 승인 (R20, R21, R26).

body: 마지막으로 검증된 ReviewRequest 모양의 값
draft: /review를 통과하지 않은 값. 있으면 '검증되지 않음'이다.
"""

import copy
import logging
from collections.abc import Callable
from functools import wraps

import streamlit as st
from streamlit import runtime
from streamlit.runtime.scriptrunner import get_script_run_ctx

from frontend import api

logger = logging.getLogger(__name__)

DOCUMENTS = {"contract": "계약서", "registry": "등기부"}
FAILED = "화면을 처리하지 못했습니다. 새로 고친 뒤 다시 시도해 주세요."
_VIEW_KEYS = (
    "pending_fields",
    "preview",
    "preview_error",
    "cleared_fields",
    "excluded_phrase_count",
)


def safe(callback: Callable) -> Callable:
    """콜백 예외의 메시지에 담긴 입력값이 콘솔에 남지 않게 한다."""

    @wraps(callback)
    def wrapper(*args: object, **kwargs: object) -> None:
        try:
            callback(*args, **kwargs)
        except Exception:  # noqa: BLE001
            logger.error("화면 처리에 실패했습니다.")
            st.session_state["error"] = FAILED

    return wrapper


def current() -> dict | None:
    """입력 칸에 보여 줄 값. 미검증 값이 있으면 그것이다."""
    return st.session_state.get("draft") or st.session_state.get("body")


def unverified() -> bool:
    return st.session_state.get("draft") is not None


def can_analyze() -> bool:
    """검증된 값이 있고 미검증 입력이 없어야 분석할 수 있다."""
    return "body" in st.session_state and not unverified()


def key(name: str) -> str:
    """입력 칸의 키. 회차가 바뀌면 이전 칸의 값은 세션에서 사라진다."""
    return f"w{st.session_state.get('round', 0)}:{name}"


def next_round() -> None:
    for name in [k for k in st.session_state if str(k).startswith("w")]:
        if ":" in name:
            del st.session_state[name]
    st.session_state["round"] = st.session_state.get("round", 0) + 1


def drop_result() -> None:
    st.session_state.pop("result", None)
    st.session_state.pop("stale", None)


def mark_stale() -> None:
    """결과가 있으면 '바뀌기 전 결과'로 표시한다."""
    if "result" in st.session_state:
        st.session_state["stale"] = True


def submit(body: dict, keep_approval: bool = False) -> None:
    """/review로 검증한다. 실패하면 입력을 미검증으로 남기고 승인을 지운다."""
    session = st.session_state
    session["error"] = None
    if not keep_approval:
        session.pop("approval", None)
    try:
        data = api.review(body)
    except api.ApiError as error:
        apply_review_error(body, error.message)
        return
    apply_review(body, data)


def apply_review_error(body: dict, message: str) -> None:
    """검증하지 못한 입력을 남기고 승인을 지운다."""
    st.session_state["draft"] = body
    st.session_state["error"] = message
    st.session_state.pop("approval", None)


def apply_review(body: dict, data: dict) -> None:
    """/review 응답을 검증된 값으로 반영한다."""
    session = st.session_state
    state = data["masking_state"]
    session["body"] = {
        **body,
        **{
            name: data[name]
            for name in ("contract", "registry", "identity_matches", "extra_phrases")
        },
        "masking_states": [state] if state else [],
    }
    session["view"] = {name: data[name] for name in _VIEW_KEYS}
    session.pop("draft", None)
    approval = session.get("approval")
    preview = data["preview"]
    if approval and (not preview or preview["terms"] != approval["terms"]):
        session.pop("approval")
    next_round()


@safe
def change(mutate: Callable[[dict], None], keep_approval: bool = False) -> None:
    """지금 값의 사본을 고쳐 검증한다."""
    # keep_approval은 확인 체크만 바꾼 경우다. 그 밖에는 값이 바뀌어 결과를 버린다.
    if keep_approval:
        mark_stale()
    else:
        drop_result()
    body = copy.deepcopy(current())
    mutate(body)
    submit(body, keep_approval)


@safe
def retry() -> None:
    submit(st.session_state["draft"])


@safe
def cancel() -> None:
    """마지막으로 검증된 값으로 되돌린다."""
    st.session_state.pop("draft", None)
    st.session_state["error"] = None
    next_round()


@safe
def approve() -> None:
    if not unverified():
        st.session_state["approval"] = st.session_state["view"]["preview"]
        mark_stale()


def forget_uploads(files: list) -> None:
    """업로드 저장소에서 원본 파일을 지운다."""
    context = get_script_run_ctx()
    if not (context and runtime.exists()):
        return
    manager = runtime.get_instance().uploaded_file_mgr
    for file in files:
        manager.remove_file(context.session_id, file.file_id)


@safe
def clear_all() -> None:
    """이 세션의 모든 키를 지우고 업로드 칸을 새로 만든다."""
    context = get_script_run_ctx()
    if context and runtime.exists():
        manager = runtime.get_instance().uploaded_file_mgr
        manager.remove_session_files(context.session_id)
    uploads = st.session_state.get("uploads", 0) + 1
    st.session_state.clear()
    # 이전 업로드 칸이 다시 쓰이지 않게 회차만 남긴다.
    st.session_state["uploads"] = uploads
