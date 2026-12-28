"""결과 화면 (R7~R9, R13~R21, R23). 세션의 응답을 읽기만 한다.

문서, 사용자 입력, 조문, AI 설명, ID는 st.text로만 보여 준다 (R17).
"""

from collections.abc import Callable

import streamlit as st

from frontend import analysis, cards, residence, state
from frontend.cards import CHECK, HOLD, NONE
from frontend.fields_view import STATUS_LABELS

STALE = "확인이나 승인을 바꾸기 전의 결과입니다. 다시 분석해야 반영됩니다."
BLOCKED = "외부 전송 승인이 적용되지 않은 조건에서 분석한 결과입니다."
NOTICES = (
    "개수는 위험도나 사기 확률이 아닙니다.",
    (
        "'확인 필요'는 다시 확인하라는 뜻이며 위법이나 무효라는 뜻이 아닙니다. "
        "'신호 없음'은 이 점검에서 찾은 문제가 없다는 뜻이며, "
        "계약에 문제가 없다는 보장이 아닙니다."
    ),
)
FAILED_CHECKS = {
    "documents": "문서 대조를 하지 못했습니다. 다시 분석해 주세요.",
    "term_signals": "특약 점검을 하지 못했습니다. 다시 분석해 주세요.",
}
NO_DOCUMENT_RESULT = (
    "문서 대조를 하지 못해 분석 기준일, 등기부 발급일, 경과 일수, "
    "말소된 권리를 표시할 수 없습니다."
)


def _masker(body: dict) -> Callable[..., str]:
    """'원문보기'가 꺼져 있으면 거주지 주소를 가리는 함수. 세션의 값은 그대로다."""
    show = st.toggle(
        "원문보기 (거주지 주소 표시)",
        key=f"orig{st.session_state.get('result_round', 0)}",
    )
    states = body["masking_states"]
    # 예전 주소를 모두 알 수 없으면 원문과 특약 문장을 통째로 가린다 (E8).
    unknown = not states or any(s["overflow"] for s in states)
    homes = residence.addresses(body)
    homes += [a for s in states for a in s["addresses"]]
    kept = residence.properties(body)

    def masked(text: str, original: bool = False, whole: bool = False) -> str:
        if show:
            return text
        if whole or (original and unknown):
            return residence.HIDDEN
        return residence.mask(text, homes, kept)

    return masked


def _value(path: str, value: str | None) -> str:
    if value is None:
        return "값 없음"
    name = path.rpartition(".")[2]
    if name in ("deposit", "monthly_rent", "max_claim_amount") and value.isdigit():
        return f"{int(value):,}원"
    if name == "status":
        return STATUS_LABELS.get(value, value)
    if name == "partially_cancelled":
        return {"true": "예", "false": "아니요"}.get(value, value)
    return value


def _evidence(item: dict, masked: Callable[..., str]) -> None:
    path = item["path"]
    line = cards.label(path)
    if not cards.is_list(path):
        line += f": {masked(_value(path, item['value']))}"
    st.text(line if item["confirmed"] else f"{line} (미확인)")
    if source := item["source_text"]:
        # 이름과 소유자 목록의 원문에는 거주지 주소가 함께 있을 수 있어 전체를 가린다.
        name = path.endswith(".name") or path == "registry.owners"
        st.caption("원문")
        st.text(masked(source, original=True, whole=name))


def _article(article: dict) -> None:
    st.text(f"{article['law_name']} {article['article_number']} {article['title']}")
    st.text(f"시행일 {article['effective_date']} · 수집일 {article['collected_at']}")
    st.link_button("출처", article["source_url"])
    with st.expander("조문 원문"):
        st.text(article["text"])


def _signal(item: dict, masked: Callable[..., str]) -> None:
    st.markdown(
        f"**{cards.RULE_NAMES.get(item['rule_id'], '점검')}** · {item['status']}"
    )
    st.text(item["reason"])
    for article in item["articles"]:
        _article(article)
    if item["explanation"]:
        st.caption("AI 설명")
        st.text(masked(item["explanation"]))


def _card(card: list[dict], number: int, masked: Callable[..., str]) -> None:
    """특약 카드는 번호와 문장을 맨 위에 한 번만 보여 준다."""
    with st.container(border=True):
        st.markdown(f"**카드 {number}**")
        if term := cards.term_number(card[0]):
            st.text(f"대상: 특약 {term}")
            sentence = card[0]["evidence"][0]
            st.text(masked(sentence["value"] or "", original=True))
            if not sentence["confirmed"]:
                st.caption("미확인")
        else:
            st.text(f"대상: {cards.label(cards.target(card[0]))}")
        for item in card:
            _signal(item, masked)
            if not term:
                for fact in item["evidence"]:
                    _evidence(fact, masked)


def _dates(documents: dict) -> None:
    st.text(f"분석 기준일: {documents['analysis_date']}")
    issued, elapsed = documents["issued_date"], documents["elapsed_days"]
    st.text(f"등기부 발급일: {issued or '값 없음'}")
    if elapsed is not None:
        st.text(f"경과 일수: {elapsed}일")
    elif issued:
        st.text(
            "발급일이 미확인이거나 분석일보다 뒤라 경과 일수를 계산하지 않았습니다."
        )


def _cancelled(paths: list[str], body: dict) -> None:
    if not paths:
        return
    st.subheader("말소된 권리(판정에서 제외)")
    for path in paths:
        group, _, right_id = path.removeprefix("registry.").partition("[")
        field = body["registry"][group]
        for right in field["value"] or []:
            if right["right_id"] == right_id.rstrip("]"):
                line = (
                    f"{right['kind']} · 순위번호 {right['rank_number']} · "
                    f"{right['right_id']}"
                )
                st.text(line if field["confirmed"] else f"{line} (미확인)")


def _unreadable(body: dict) -> None:
    for kind, label in state.DOCUMENTS.items():
        if body[kind] and (pages := body[kind]["unreadable_pages"]):
            numbers = ", ".join(map(str, pages))
            st.warning(f"{label}: 부분 추출입니다. 읽지 못한 페이지: {numbers}페이지")


def render() -> None:
    session = st.session_state
    result, body = session["result"], state.current()
    documents, terms = result["documents"], result["term_signals"]
    st.button("검토로 돌아가기", key="back", on_click=analysis.show_review)
    st.button(
        "다시 분석",
        key="analyze",
        on_click=analysis.start,
        disabled=not state.can_analyze(),
    )

    if session.get("stale"):
        st.warning(STALE)
    if any(s["reason_code"] == "EXTERNAL_BLOCKED" for s in terms or []):
        st.info(BLOCKED)
    failed = [name for name in FAILED_CHECKS if result[name] is None]
    for name in failed:
        st.warning(FAILED_CHECKS[name])

    sections = cards.group(documents["signals"] if documents else [], terms or [])
    st.subheader("점검 결과")
    st.markdown(
        " · ".join(f"{status} {len(sections[status])}건" for status in sections)
    )
    if failed:
        st.caption("하지 못한 점검은 카드 수에 빠져 있습니다.")
    for notice in NOTICES:
        st.caption(notice)

    if documents:
        _dates(documents)
    else:
        st.info(NO_DOCUMENT_RESULT)
    _unreadable(body)
    masked = _masker(body)

    number = 0
    for status in (CHECK, HOLD, NONE):
        title = f"{status} {len(sections[status])}건"
        if status == NONE:
            area = st.expander(title)
        else:
            st.subheader(title)
            area = st.container()
        with area:
            for card in sections[status]:
                number += 1
                _card(card, number, masked)
    if documents:
        _cancelled(documents["cancelled_rights"], body)
