"""거주지 주소 가림과 '원문보기' (RPT-01 R15, R23)."""

import pytest
from streamlit.testing.v1 import AppTest

from frontend import residence
from frontend.tests.result_samples import (
    CHECK,
    NONE,
    all_text,
    analyzed,
    evidence,
    response,
    signal,
    term,
)
from frontend.tests.samples import HOME, Backend, open_app, widget

HIDDEN = residence.HIDDEN
OLD = "부산광역시 해운대구 지난로 9"
PROPERTY = "가상로 12 202호"


def _toggle(app: AppTest) -> AppTest:
    toggle = next(t for t in app.toggle if t.key.startswith("orig"))
    return toggle.set_value(not toggle.value).run()


def _result(home: str = HOME) -> dict:
    spaced = home.replace(" ", "\n", 1).replace(" ", "  ")
    name = evidence(
        "contract.landlords[landlord-1].name", "홍길동", source=f"{home} 이름줄"
    )
    owner = signal(
        "OWNER",
        "contract.landlords[landlord-1].name",
        CHECK,
        [
            name,
            evidence("registry.issued_date", "2026-12-28", source=f"날짜줄 {home}"),
            evidence("contract.property_address", PROPERTY),
        ],
    )
    return response(
        [owner],
        [term(1, "TERM_LLM", NONE, f"통지는 {spaced}로", explanation=f"{home} 설명")],
    )


def _shows(text: str, address: str) -> bool:
    return "".join(address.split()) in "".join(text.split())


@pytest.mark.parametrize("change", ["current", "edited", "removed"])
def test_rpt01_ac16_residence_is_hidden(backend: Backend, change: str) -> None:
    """현재 주소와 고치거나 지운 주소를 가리고 부동산 소재지는 보여 준다."""
    # given
    home = HOME if change == "current" else OLD
    backend.response = _result(home)
    app = open_app("contract")
    if change != "current":
        name = "contract.landlords.0.address"
        app.toggle(key="show_residence").set_value(True).run()
        widget(app, "text_input", name).set_value(OLD).run()
        if change == "edited":
            widget(app, "text_input", name).set_value("새 주소 1").run()
        else:
            widget(app, "button", "del:landlord-1").click().run()

    # when
    analyzed(app)

    # then
    text = all_text(app)
    assert not _shows(text, home) and HIDDEN in text
    assert PROPERTY in text

    # when
    _toggle(app)

    # then
    assert _shows(all_text(app), home)
    assert app.session_state["result"] == _result(home)


@pytest.mark.parametrize(
    ("home", "prop", "text", "expected"),
    [
        (
            "서울특별시 강남구 가상로 12",
            "서울특별시 강남구 가상로 12, 202호",
            "서울특별시 강남구 가상로 12, 202호 / 서울특별시 강남구 가상로 12",
            f"서울특별시 강남구 가상로 12, 202호 / {HIDDEN}",
        ),
        ("가상로 12", "가상로12", "주소 가상로 12", "주소 가상로 12"),
        ("가상로 12", "가상동 1", "가상로\n 12 그리고 가상로12", None),
    ],
)
def test_rpt01_ac16_property_address_wins(home, prop, text, expected) -> None:
    """부동산 소재지 부분은 더 짧은 거주지 주소로 가리지 않는다."""
    # when
    masked = residence.mask(text, [home], [prop])

    # then
    assert masked == (expected or f"{HIDDEN} 그리고 {HIDDEN}")


@pytest.mark.parametrize("unknown", ["empty", "overflow"])
def test_rpt01_ac25_unknown_candidates_hide_all_sources(
    backend: Backend, unknown: str
) -> None:
    """후보를 모두 알 수 없으면 원문과 특약 문장을 모두 가린다."""
    # given
    backend.response = _result()
    backend.overflow = unknown == "overflow"
    app = open_app("contract")
    if unknown == "empty":
        app.session_state["body"]["masking_states"] = []

    # when
    analyzed(app)

    # then
    text = all_text(app)
    for part in ("통지는", "이름줄", "날짜줄"):
        assert part not in text
    assert "OWNER 확인 필요 사유" in text and PROPERTY in text
    assert CHECK in text

    # when
    _toggle(app)

    # then
    text = all_text(app)
    assert "통지는" in text and "이름줄" in text and "날짜줄" in text


def test_rpt01_ac24_original_view_is_independent(backend: Backend) -> None:
    """'원문보기'는 승인, 결과의 최신 여부, API 호출과 무관하다."""
    # given
    backend.response = response(terms=[term(1, "TERM_LLM", NONE, f"[전화번호] {HOME}")])
    app = open_app("contract")
    app.button(key="approve").click().run()
    analyzed(app)
    approval = app.session_state["approval"]
    preview = app.session_state["view"]["preview"]
    calls = (len(backend.reviews), len(backend.analyses))

    # when
    _toggle(app)

    # then
    assert f"[전화번호] {HOME}" in all_text(app)

    # when
    _toggle(app)

    # then
    assert f"[전화번호] {HIDDEN}" in all_text(app)
    assert app.session_state["approval"] == approval
    assert app.session_state["view"]["preview"] == preview
    assert (len(backend.reviews), len(backend.analyses)) == calls
    assert not app.warning or "바꾸기 전" not in all_text(app)

    # when
    _toggle(app)
    app.button(key="back").click().run()
    app.button(key="show_result").click().run()

    # then
    assert not next(t for t in app.toggle if t.key.startswith("orig")).value
