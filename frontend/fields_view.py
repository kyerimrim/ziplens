"""검토용 텍스트와 추출 값의 표시와 입력 (R17~R19)."""

from collections.abc import Callable
from datetime import date

import streamlit as st

from frontend import edit, state

HIDDEN = "[거주지 주소 숨김]"
IDENTITY_NOTE = "신원 비교는 참고 신호입니다. '일치'여도 본인 확인이 아닙니다."
STATUSES = ["ACTIVE", "CANCELLED", "UNKNOWN"]
STATUS_LABELS = {
    "ACTIVE": "유효(ACTIVE)",
    "CANCELLED": "말소(CANCELLED)",
    "UNKNOWN": "확인 필요(UNKNOWN)",
}
_MIN_DATE, _MAX_DATE = date(1900, 1, 1), date(2100, 12, 31)


def _at(body: dict, path: tuple) -> object:
    for step in path:
        body = body[step]
    return body


def _on_value(name: str, path: tuple) -> None:
    value = st.session_state[name]
    if isinstance(value, date):
        value = value.isoformat()
    state.change(lambda body: edit.set_value(_at(body, path), value))


def _on_confirm(name: str, path: tuple) -> None:
    checked = st.session_state[name]
    state.change(
        lambda body: _at(body, path).update(confirmed=checked), keep_approval=True
    )


def _on_edit(mutate: Callable[[dict, dict], None]) -> None:
    """항목 추가·삭제. mutate는 (body, 지금까지 쓴 번호)를 받는다."""
    used = st.session_state.setdefault("used_ids", {})
    edit.remember_ids(used, state.current())
    state.change(lambda body: mutate(body, used))


def _button(label: str, name: str, mutate: Callable[[dict, dict], None]) -> None:
    st.button(label, key=state.key(name), on_click=_on_edit, args=(mutate,))


def _source(field: dict, hide: bool = False) -> None:
    if field.get("source_text"):
        text = field["source_text"]
        # 이름의 근거 줄에 거주지 주소가 함께 있을 수 있다.
        if not st.session_state.get("show_residence"):
            for address in _residences(state.current()):
                text = text.replace(address, HIDDEN)
        st.caption("근거")
        st.text(HIDDEN if hide else text)


def _confirm(label: str, path: tuple, field: dict) -> None:
    name = state.key(f"confirm:{'.'.join(map(str, path))}")
    # 입력 칸이 따로 없는 목록과 특약은 여기서 신뢰도를 알린다.
    low = isinstance(field["value"], list) and field["confidence"] == "low"
    if low:
        st.caption(f"{label}: 신뢰도 낮음")
    st.checkbox(
        f"원본과 같음: {label}",
        value=field["confirmed"],
        key=name,
        disabled=field["value"] is None or state.unverified(),
        on_change=_on_confirm,
        args=(name, path),
    )


def _field(label: str, path: tuple, kind: str = "text", hide: bool = False) -> None:
    """입력 칸, 확인 체크, 신뢰도, 근거를 그린다."""
    field = _at(state.current(), path)
    name = state.key(".".join(map(str, path)))
    value = field["value"]
    common = {"key": name, "on_change": _on_value, "args": (name, path)}
    if field["confidence"] == "low" and value is not None:
        label = f"{label} (신뢰도 낮음)"
    if kind == "int":
        st.number_input(label, value=value, step=1, min_value=0, **common)
    elif kind == "date":
        day = date.fromisoformat(value) if value else None
        st.date_input(
            label,
            value=day,
            min_value=min(_MIN_DATE, day or _MIN_DATE),
            max_value=max(_MAX_DATE, day or _MAX_DATE),
            **common,
        )
    elif kind == "status":
        st.selectbox(
            label,
            STATUSES,
            index=STATUSES.index(value) if value else None,
            format_func=STATUS_LABELS.get,
            **common,
        )
    else:
        st.text_input(label, value=value or "", **common)
    _confirm(label, path, field)
    _source(field, hide)


def _person(label: str, path: tuple, show: bool) -> None:
    _field(f"{label} 이름", (*path, "name"), hide=False)
    if show:
        _field(f"{label} 주소", (*path, "address"))
    else:
        st.caption(f"{label} 주소: {HIDDEN}")


def _residences(body: dict) -> list[str]:
    contract, registry = body.get("contract"), body.get("registry")
    people = []
    if contract:
        people += [p for g in edit.PARTY_GROUPS for p in contract[g]]
    if registry:
        people += registry["owners"]["value"] or []
    return [p["address"]["value"] for p in people if p["address"]["value"]]


def _review_text(kind: str, show: bool, residences: list[str]) -> None:
    document = st.session_state.get("review_documents", {}).get(kind)
    if not document:
        return
    with st.expander(f"{state.DOCUMENTS[kind]} 검토용 텍스트", expanded=True):
        for page in document["pages"]:
            text = page["text"]
            if not show:
                spans = [
                    d
                    for d in document["detections"]
                    if d["kind"] == "residence_address"
                    and d["page_number"] == page["page_number"]
                ]
                for span in sorted(spans, key=lambda d: d["start"], reverse=True):
                    text = text[: span["start"]] + HIDDEN + text[span["end"] :]
                for address in residences:
                    text = text.replace(address, HIDDEN)
            st.caption(f"{page['page_number']}페이지")
            st.text(text)


def _warn_unreadable(document: dict) -> None:
    if pages := document["unreadable_pages"]:
        numbers = ", ".join(map(str, pages))
        st.warning(f"부분 추출입니다. 읽지 못한 페이지: {numbers}페이지")


def _contract(contract: dict, show: bool) -> None:
    _warn_unreadable(contract)
    _field("임차주택 소재지", ("contract", "property_address"))
    for group, label in (
        ("landlords", "임대인"),
        ("tenants", "임차인"),
        ("agents", "대리인"),
    ):
        for index, party in enumerate(contract[group]):
            st.markdown(f"**{label} {index + 1}** ({party['party_id']})")
            _person(label, ("contract", group, index), show)
            _button(
                "삭제",
                f"del:{party['party_id']}",
                lambda body, used, g=group, i=index: body["contract"][g].pop(i),
            )
        _button(
            f"{label} 추가",
            f"add:{group}",
            lambda body, used, g=group: edit.add_party(body["contract"], g, used),
        )
    for name, label, kind in (
        ("deposit", "보증금(원)", "int"),
        ("monthly_rent", "월세(원)", "int"),
        ("start_date", "시작일", "date"),
        ("end_date", "종료일", "date"),
        ("contract_date", "계약일", "date"),
    ):
        _field(label, ("contract", name), kind)

    st.subheader("특약")
    terms = contract["special_terms"]
    for index, term in enumerate(terms["value"] or []):
        name = state.key(f"term:{index}")
        st.text_area(
            f"특약 {term['number']}",
            value=term["text"],
            key=name,
            on_change=lambda n=name, i=index: state.change(
                lambda body: edit.set_term(body["contract"], i, st.session_state[n])
            ),
        )
        _button(
            f"특약 {term['number']} 삭제",
            f"delterm:{index}",
            lambda body, used, i=index: edit.remove_term(body["contract"], i),
        )
    _button("특약 추가", "addterm", lambda body, used: edit.add_term(body["contract"]))
    if terms["value"] is not None:
        _confirm("특약", ("contract", "special_terms"), terms)
    _source(terms)


def _list_confirm(label: str, registry: dict, name: str) -> None:
    _confirm(label, ("registry", name), registry[name])


def _on_right(name: str, group: str, index: int, attribute: str) -> None:
    value = st.session_state[name]
    state.change(
        lambda body: edit.set_right(body["registry"], group, index, attribute, value)
    )


def _right(group: str, index: int, right: dict) -> None:
    path = ("registry", group, "value", index)
    st.markdown(f"**{right['right_id']}**")
    kinds = edit.MORTGAGE_KINDS if group == "mortgages" else edit.RESTRICTION_KINDS
    for attribute, label in (("kind", "종류"), ("rank_number", "순위번호")):
        name = state.key(f"{right['right_id']}.{attribute}")
        common = {
            "key": name,
            "on_change": _on_right,
            "args": (name, group, index, attribute),
        }
        if attribute == "kind":
            st.selectbox(label, kinds, index=kinds.index(right["kind"]), **common)
        else:
            st.text_input(label, value=right["rank_number"], **common)
    name = state.key(f"{right['right_id']}.partial")
    st.checkbox(
        "일부 말소",
        value=right["partially_cancelled"],
        key=name,
        on_change=_on_right,
        args=(name, group, index, "partially_cancelled"),
    )
    _field("상태", (*path, "status"), "status")
    if right.get("max_claim_amount"):
        _field("채권최고액(원)", (*path, "max_claim_amount"), "int")
    _button(
        "삭제",
        f"del:{right['right_id']}",
        lambda body, used: edit.remove_right(body["registry"], group, index),
    )


def _registry(registry: dict, show: bool) -> None:
    _warn_unreadable(registry)
    _field("부동산 주소", ("registry", "property_address"))
    _field("도로명주소", ("registry", "road_address"))
    _field("열람·발급일", ("registry", "issued_date"), "date")

    st.subheader("소유자")
    owners = registry["owners"]
    for index, owner in enumerate(owners["value"] or []):
        st.markdown(f"**소유자 {index + 1}** ({owner['owner_id']})")
        _person("소유자", ("registry", "owners", "value", index), show)
        _button(
            "삭제",
            f"del:{owner['owner_id']}",
            lambda body, used, i=index: edit.remove_owner(body["registry"], i),
        )
    _button(
        "소유자 추가",
        "add:owners",
        lambda body, used: edit.add_owner(body["registry"], used),
    )
    _list_confirm("소유자 목록", registry, "owners")
    _source(owners, hide=not show)

    for group, label in (
        ("gapgu_restrictions", "갑구 권리"),
        ("mortgages", "근저당권·저당권"),
        ("eulgu_restrictions", "을구의 그 밖의 권리"),
    ):
        st.subheader(label)
        field = registry[group]
        if field["value"] is None:
            st.warning(f"{label}: 추출하지 못했습니다.")
            _button(
                f"{label}: 권리 없음",
                f"none:{group}",
                lambda body, used, g=group: edit.no_rights(body["registry"], g),
            )
        elif not field["value"]:
            st.write("권리 없음")
        for index, right in enumerate(field["value"] or []):
            _right(group, index, right)
        _button(
            f"{label} 추가",
            f"add:{group}",
            lambda body, used, g=group: edit.add_right(body["registry"], g, used),
        )
        _list_confirm(label, registry, group)
        _source(field)


def render() -> None:
    body = state.current()
    if not body:
        return
    show = st.toggle("원문보기 (거주지 주소 표시)", key="show_residence")
    if cleared := st.session_state.get("view", {}).get("cleared_fields"):
        st.warning(
            "개인정보가 섞인 이름·주소를 비웠습니다. 다시 입력해 주세요: "
            + ", ".join(cleared)
        )
    if body["identity_matches"]:
        st.subheader("신원 비교")
        for match in body["identity_matches"]:
            st.write(
                f"{match['landlord_name'] or match['party_id']}: ", match["result"]
            )
        st.caption(IDENTITY_NOTE)
    residences = _residences(body)
    for kind, label in state.DOCUMENTS.items():
        if not body[kind]:
            continue
        st.header(label)
        text, values = st.columns(2)
        with text:
            _review_text(kind, show, residences)
        with values:
            (_contract if kind == "contract" else _registry)(body[kind], show)
