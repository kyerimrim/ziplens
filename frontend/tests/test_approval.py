import pytest

from frontend.tests.samples import Backend, open_app, widget


def _approved(backend: Backend) -> object:
    app = open_app("contract", "registry")
    app.button(key="approve").click().run()
    assert app.session_state["approval"]
    return app


@pytest.mark.parametrize(
    ("kind", "name", "value"),
    [
        ("text_area", "term:0", "바꾼 특약"),
        ("text_input", "contract.landlords.0.name", "박민수"),
        ("number_input", "contract.deposit", 5),
        ("text_area", "phrases", "가상 상가"),
    ],
)
def test_doc03_ac25_change_drops_approval(
    backend: Backend, kind: str, name: str, value: object
) -> None:
    """값을 고치면 승인이 없어지고 다시 검증하며 확인이 풀린다."""
    # given
    app = _approved(backend)
    calls = len(backend.reviews)

    # when
    widget(app, kind, name).set_value(value).run()

    # then
    assert "approval" not in app.session_state
    assert len(backend.reviews) == calls + 1
    if name == "contract.deposit":
        assert not widget(app, "checkbox", f"confirm:{name}").value


def test_doc03_ac25_confirm_keeps_approval(backend: Backend) -> None:
    """확인 체크만 바꾸면 승인을 유지한다."""
    # given
    app = _approved(backend)
    calls = len(backend.reviews)

    # when
    widget(app, "checkbox", "confirm:contract.deposit").check().run()

    # then
    assert app.session_state["approval"]
    assert len(backend.reviews) == calls + 1
    assert widget(app, "checkbox", "confirm:contract.deposit").value
