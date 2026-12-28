"""ZipLens 문서 검토 화면. 표시와 입력만 맡는다 (R15)."""

import logging

import streamlit as st

from frontend import approval_view, fields_view, state, upload_view

DISCLAIMER = (
    "본 결과는 사전 점검 보조 정보이며 법률 자문이 아닙니다. "
    "계약 전 전문가 확인을 권장합니다."
)


def _render_status() -> None:
    if message := st.session_state.get("error"):
        st.error(message)
    if state.unverified():
        st.warning("검증되지 않음: 입력한 값은 아직 반영되지 않았습니다.")
        st.button("다시 시도", key="retry", on_click=state.retry)
        st.button("입력 취소", key="cancel", on_click=state.cancel)


def main() -> None:
    st.title("ZipLens 문서 검토")
    st.button("모두 지우기", key="clear", on_click=state.clear_all)
    upload_view.render()
    _render_status()
    fields_view.render()
    approval_view.render()
    st.caption(DISCLAIMER)


try:
    main()
except Exception:  # noqa: BLE001
    # 예외 메시지에 입력값이 담길 수 있어 고정 문구만 남긴다.
    logging.getLogger(__name__).error("화면 처리에 실패했습니다.")
    st.error(state.FAILED)
