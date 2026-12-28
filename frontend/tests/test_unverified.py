import ast
from pathlib import Path

import pytest

from frontend.api import UNREACHABLE
from frontend.tests.samples import (
    Backend,
    open_app,
    screen_text,
    session_dump,
    upload,
    widget,
)

PHONE = "010-1234-5678"


def _failed_edit(backend: Backend, message: str) -> object:
    """승인한 화면에서 전화번호를 넣었으나 /review가 실패한 상태를 만든다."""
    app = open_app("contract", "registry")
    app.button(key="approve").click().run()
    backend.failures.append(message)
    widget(app, "text_area", "term:0").set_value(PHONE).run()
    return app


@pytest.mark.parametrize(
    "message", [UNREACHABLE, "잘못된 요청입니다.", "검토 내용이 너무 큽니다."]
)
def test_doc03_ac44_failed_review_keeps_input(backend: Backend, message: str) -> None:
    """실패하면 입력을 남기고 승인·확인·분석을 막으며 재시도로 반영한다."""
    # when
    app = _failed_edit(backend, message)

    # then
    assert message in screen_text(app) and "검증되지 않음" in screen_text(app)
    assert widget(app, "text_area", "term:0").value == PHONE
    saved = app.session_state["body"]["contract"]["special_terms"]["value"]
    assert saved[0]["text"] == "특약 내용 1"
    assert "approval" not in app.session_state
    assert widget(app, "checkbox", "confirm:contract.deposit").disabled
    assert not any(b.key == "approve" for b in app.button)
    assert app.session_state["draft"]

    # when
    app.button(key="retry").click().run()

    # then
    assert widget(app, "text_area", "term:0").value == "[전화번호]"
    assert "draft" not in app.session_state
    assert PHONE not in session_dump(app)


def test_doc03_ac29_unreachable_backend_blocks_approval(backend: Backend) -> None:
    """연결할 수 없으면 안내하고 승인할 수 없다."""
    # when
    app = _failed_edit(backend, UNREACHABLE)

    # then
    assert UNREACHABLE in screen_text(app)
    assert not any(b.key == "approve" for b in app.button)


def test_doc03_ac29_frontend_does_not_import_backend() -> None:
    """화면 코드는 backend를 import하지 않는다."""
    # given
    files = Path(__file__).resolve().parents[1].glob("*.py")

    # when
    names = [
        name
        for path in files
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Import | ast.ImportFrom)
        for name in (
            [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else [a.name for a in node.names]
        )
    ]

    # then
    assert names and not any(n.split(".")[0] == "backend" for n in names)


@pytest.mark.parametrize("action", ["cancel", "replace", "clear"])
def test_doc03_ac45_unverified_input_is_removed(backend: Backend, action: str) -> None:
    """입력 취소, 문서 교체, 모두 지우기 뒤에는 입력값이 없다."""
    # given
    app = _failed_edit(backend, UNREACHABLE)

    # when
    if action == "replace":
        upload(app, "contract")
    else:
        app.button(key=action).click().run()

    # then
    assert PHONE not in session_dump(app)
    if action == "cancel":
        assert widget(app, "text_area", "term:0").value == "특약 내용 1"


def test_doc03_ac45_failed_extract_drops_files(backend: Backend) -> None:
    """추출이 연결 오류여도 원본 파일이 세션에 없다."""
    # given
    backend.extract_error = UNREACHABLE

    # when
    app = open_app("contract")

    # then
    assert UNREACHABLE in screen_text(app)
    assert "%PDF" not in session_dump(app)
    assert not app.file_uploader[0].value
