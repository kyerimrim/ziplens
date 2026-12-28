"""추가 문구, 미리보기, 승인 (R12, R13, R24)."""

import streamlit as st

from frontend import state

EXCLUDED = (
    "주민등록번호, 전화번호 등은 자동으로 가려지므로 목록에서 뺐습니다. "
    "이름 등 다른 문구를 함께 적었다면 그 부분만 다시 입력해 주세요."
)


def _on_phrases(name: str) -> None:
    lines = [x.strip() for x in st.session_state[name].splitlines()]
    state.change(lambda body: body.update(extra_phrases=[x for x in lines if x]))


def render() -> None:
    body = state.current()
    if not body:
        return
    view = st.session_state.get("view", {})
    st.header("외부 AI 점검 전송 승인")
    name = state.key("phrases")
    st.text_area(
        "추가로 가릴 문구 (한 줄에 하나)",
        value="\n".join(body["extra_phrases"]),
        key=name,
        on_change=_on_phrases,
        args=(name,),
    )
    if view.get("excluded_phrase_count"):
        st.warning(EXCLUDED)
    if view.get("preview_error"):
        st.warning(view["preview_error"])
    preview = view.get("preview")
    if not preview or state.unverified():
        return
    st.caption("아래 내용만 외부 AI에 보냅니다.")
    for term in preview["terms"]:
        st.text(f"{term['number']}. {term['text']}")
    if st.session_state.get("approval"):
        st.success("전송을 승인했습니다.")
    else:
        st.button("이 내용으로 승인", key="approve", on_click=state.approve)
