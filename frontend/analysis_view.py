"""'분석하기'와 안내, '결과 보기', 진행 화면 (R4, R5, R7)."""

import streamlit as st

from frontend import analysis, state


def render_start() -> None:
    session = st.session_state
    if state.current() and state.can_analyze():
        view = session.get("view", {})
        if pending := view.get("pending_fields"):
            st.info(
                f"확인하지 않았거나 값이 없는 항목이 {len(pending)}개 있습니다. "
                "관련 점검은 '점검 보류'로 나옵니다."
            )
        if view.get("preview") and not session.get("approval"):
            st.info(
                "전송을 승인하지 않아 특약의 AI 점검은 하지 않고 규칙 점검만 합니다."
            )
    st.button(
        "분석하기",
        key="analyze",
        on_click=analysis.start,
        disabled=not state.can_analyze(),
    )
    if "result" in session:
        st.button("결과 보기", key="show_result", on_click=analysis.show_result)


def render_progress() -> None:
    st.info("분석하고 있습니다. 최대 3분쯤 걸립니다.")
