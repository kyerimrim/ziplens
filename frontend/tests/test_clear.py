from frontend.tests.samples import Backend, open_app, session_dump, widget


def test_doc03_ac28_session_and_clear(backend: Backend) -> None:
    """원본은 남지 않고 '모두 지우기'는 다른 키까지 비운다."""
    # given
    app = open_app("contract", "registry")
    widget(app, "text_area", "term:0").set_value("010-1234-5678").run()
    assert "%PDF" not in session_dump(app)
    assert widget(app, "text_area", "term:0").value == "[전화번호]"
    assert "010-1234-5678" not in session_dump(app)
    app.session_state["other_feature"] = "결과"

    # when
    app.button(key="clear").click().run()

    # then
    state = app.session_state._state.filtered_state
    assert not {"body", "view", "results", "review_documents", "other_feature"} & set(
        state
    )
    assert "특약" not in session_dump(app)
    assert not app.file_uploader[0].value
