from frontend.tests.samples import Backend, open_app, screen_text, upload, widget

GUIDE = "두 문서를 함께 다시 올려"


def test_doc03_ac24_reupload_failed_document_only(backend: Backend) -> None:
    """실패한 문서만 다시 올리면 고친 값이 유지되고 신원은 확인 불가다."""
    # given
    backend.registry_error = "암호가 걸려 있습니다."
    app = open_app("contract", "registry")
    assert "암호가 걸려" in screen_text(app)
    widget(app, "number_input", "contract.deposit").set_value(777).run()

    # when
    backend.registry_error = None
    upload(app, "registry")

    # then
    assert list(backend.extracts[-1]) == ["registry"]
    assert widget(app, "number_input", "contract.deposit").value == 777
    assert widget(app, "text_input", "registry.road_address").value == "가상로 12"
    assert "확인 불가" in screen_text(app) and GUIDE in screen_text(app)
    assert len(backend.reviews[-1]["masking_states"]) == 2


def test_doc03_ac24_replacing_registry_resets_identity(backend: Backend) -> None:
    """일치였어도 등기부만 바꾸면 확인 불가다."""
    # given
    app = open_app("contract", "registry")
    assert "일치" in screen_text(app) and GUIDE not in screen_text(app)

    # when
    upload(app, "registry")

    # then
    assert "확인 불가" in screen_text(app) and GUIDE in screen_text(app)
