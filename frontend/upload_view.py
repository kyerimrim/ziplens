"""업로드와 문서별 상태, 재업로드 (R6, R16, R20, E3)."""

import streamlit as st

from frontend import api, state


def _uploader_key(kind: str) -> str:
    return f"up{st.session_state.get('uploads', 0)}:{kind}"


def combine(body: dict | None, response: dict, sent: list[str]) -> dict:
    """새 추출 결과를 성공한 문서의 값과 합친 ReviewRequest를 만든다."""
    old = body or {}
    succeeded = [k for k in sent if response[k]["status"] == "success"]
    # 남길 이전 문서가 없으면 신원 비교와 후보를 새 응답에서 시작한다.
    fresh = not any(old.get(k) for k in state.DOCUMENTS if k not in succeeded)
    merged = {
        "contract": old.get("contract"),
        "registry": old.get("registry"),
        "contract_extraction_id": old.get("contract_extraction_id"),
        "registry_extraction_id": old.get("registry_extraction_id"),
        "extra_phrases": old.get("extra_phrases", []),
        "identity_matches": old.get("identity_matches", []),
        "masking_states": old.get("masking_states", []),
    }
    for kind in succeeded:
        merged[kind] = response[kind]["fields"]
        merged[f"{kind}_extraction_id"] = response["extraction_id"]
    if succeeded:
        new = response["masking_state"]
        merged["identity_matches"] = response["identity_matches"] if fresh else []
        # 합치기 전에 다시 추출하면 새 후보만 최신 것으로 바꾼다.
        merged["masking_states"] = [new] if fresh else [*old["masking_states"][:1], new]
    return merged


@state.safe
def extract() -> None:
    session = st.session_state
    files = {k: session.get(_uploader_key(k)) or [] for k in state.DOCUMENTS}
    sent = [kind for kind, items in files.items() if items]
    session["error"] = None
    if not sent:
        session["error"] = "계약서나 등기부를 1개 이상 올려 주세요."
        return
    try:
        response = api.extract(
            {k: [(f.name, f.getvalue()) for f in files[k]] for k in sent}
        )
    except api.ApiError as error:
        session["error"] = error.message
        session.pop("approval", None)
        return
    finally:
        # 성공과 실패에 관계없이 원본 파일은 남기지 않는다.
        state.forget_uploads([f for items in files.values() for f in items])
        for kind in state.DOCUMENTS:
            session.pop(_uploader_key(kind), None)
        session["uploads"] = session.get("uploads", 0) + 1

    results = session.setdefault("results", {})
    review_documents = session.setdefault("review_documents", {})
    for kind in sent:
        result = response[kind]
        results[kind] = result["error_message"]
        if result["status"] == "success":
            # 분석 뒤 따로 지울 수 있게 다른 데이터와 나눠 보관한다.
            review_documents[kind] = result["review_document"]
    if not any(response[k]["status"] == "success" for k in sent):
        return
    state.drop_result()
    body = combine(session.get("body"), response, sent)
    session["body"] = body
    session.pop("draft", None)
    # 이전 값의 미리보기가 새 값에 보이지 않게 한다.
    session["view"] = {}
    session.pop("approval", None)
    state.next_round()
    state.submit(body)


def render() -> None:
    for kind, label in state.DOCUMENTS.items():
        st.file_uploader(
            f"{label} (페이지 순서대로)",
            type=["pdf", "jpg", "jpeg", "png"],
            accept_multiple_files=True,
            key=_uploader_key(kind),
        )
    st.button("추출", key="extract", on_click=extract)

    body = st.session_state.get("body") or {}
    for kind, message in st.session_state.get("results", {}).items():
        label = state.DOCUMENTS[kind]
        if message:
            st.error(f"{label}: 추출 실패. {message}")
        elif body.get(kind):
            st.success(f"{label}: 추출 성공")
    ids = [body.get(f"{k}_extraction_id") for k in state.DOCUMENTS]
    if all(ids) and ids[0] != ids[1]:
        st.info("신원 비교를 하려면 두 문서를 함께 다시 올려 주세요.")
