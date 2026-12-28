from frontend.tests.samples import HOME, Backend, open_app, screen_text, widget


def test_doc03_ac26_display(backend: Backend) -> None:
    """주소는 숨기고, 부분 추출·UNKNOWN·빈 값·면책 문구를 보여 준다."""
    # when
    app = open_app("contract", "registry")
    text = screen_text(app)

    # then
    assert HOME not in text
    assert "읽지 못한 페이지: 2페이지" in text
    assert "신뢰도 낮음" in widget(app, "number_input", "contract.deposit").label
    status = widget(app, "selectbox", "registry.gapgu_restrictions.value.0.status")
    assert status.value == "UNKNOWN" and len(status.options) == 3
    assert widget(app, "checkbox", "confirm:contract.monthly_rent").disabled
    assert "법률 자문이 아닙니다" in text and "본인 확인이 아닙니다" in text
    assert "안전" not in text
    assert not any("일괄" in b.label or "모두 확인" in b.label for b in app.button)

    # when
    app.toggle(key="show_residence").set_value(True).run()

    # then
    assert HOME in screen_text(app)
