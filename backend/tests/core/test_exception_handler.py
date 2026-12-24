import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError

from backend.core.exception_handler import register_exception_handlers
from backend.core.exceptions import (
    AppException,
    BadRequestException,
    FileTooLargeException,
    MaskingFailedException,
    NotFoundException,
    ServiceUnavailableException,
    UnreadableDocumentException,
    UnsupportedFileException,
)

SECRET = "secret-value"


class Contract(BaseModel):
    deposit: int


@pytest.fixture
def app() -> FastAPI:
    """공통 예외 핸들러를 등록한 FastAPI 앱을 만든다."""
    app = FastAPI()
    register_exception_handlers(app)
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """서버 예외를 다시 던지지 않고 응답으로 받는 테스트 클라이언트를 만든다."""
    return TestClient(app, raise_server_exceptions=False)


def add_raising_route(app: FastAPI, exc: Exception) -> None:
    """호출하면 주어진 예외를 발생시키는 /raise 라우트를 추가한다."""

    @app.get("/raise")
    def raise_exception() -> None:
        raise exc


@pytest.mark.parametrize(
    ("exc_class", "status_code", "code"),
    [
        (AppException, 500, "INTERNAL_SERVER_ERROR"),
        (BadRequestException, 400, "BAD_REQUEST"),
        (NotFoundException, 404, "NOT_FOUND"),
        (FileTooLargeException, 413, "FILE_TOO_LARGE"),
        (UnsupportedFileException, 415, "UNSUPPORTED_FILE"),
        (UnreadableDocumentException, 422, "UNREADABLE_DOCUMENT"),
        (ServiceUnavailableException, 503, "SERVICE_UNAVAILABLE"),
        (MaskingFailedException, 422, "MASKING_FAILED"),
    ],
)
def test_app_exception_returns_common_format(
    app: FastAPI,
    client: TestClient,
    exc_class: type[AppException],
    status_code: int,
    code: str,
) -> None:
    """AppException과 하위 예외는 정해진 상태 코드와 공통 형식으로 응답한다."""
    # given
    add_raising_route(app, exc_class())

    # when
    response = client.get("/raise")

    # then
    assert response.status_code == status_code
    assert response.json() == {"code": code, "message": exc_class.message}


def test_app_exception_message_can_be_overridden(
    app: FastAPI, client: TestClient
) -> None:
    """예외에 메시지를 넘기면 기본 메시지 대신 그 메시지로 응답한다."""
    # given
    add_raising_route(app, NotFoundException("문서를 찾을 수 없습니다."))

    # when
    response = client.get("/raise")

    # then
    assert response.json() == {
        "code": "NOT_FOUND",
        "message": "문서를 찾을 수 없습니다.",
    }


def test_validation_error_returns_fields_without_input(
    app: FastAPI, client: TestClient
) -> None:
    """검증 오류는 필드와 사유만 알려주고 입력값은 노출하지 않는다."""

    # given
    @app.post("/contracts")
    def create_contract(contract: Contract) -> None: ...

    # when
    response = client.post("/contracts", json={"deposit": SECRET})

    # then
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["errors"] == [{"field": "body.deposit", "reason": "int_parsing"}]
    assert SECRET not in response.text


def test_unknown_url_returns_common_format(client: TestClient) -> None:
    """없는 URL은 404를 공통 형식으로 응답한다."""
    # when
    response = client.get("/unknown")

    # then
    assert response.status_code == 404
    assert response.json() == {"code": "NOT_FOUND", "message": "Not Found"}


def test_wrong_method_returns_common_format_with_headers(
    app: FastAPI, client: TestClient
) -> None:
    """허용하지 않은 메서드는 405를 공통 형식으로 응답하고 Allow 헤더를 유지한다."""

    # given
    @app.get("/only-get")
    def only_get() -> None: ...

    # when
    response = client.post("/only-get")

    # then
    assert response.status_code == 405
    assert response.json() == {
        "code": "METHOD_NOT_ALLOWED",
        "message": "Method Not Allowed",
    }
    assert response.headers["allow"] == "GET"


def test_db_operational_error_returns_503_without_detail(
    app: FastAPI, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """DB 연결 오류는 503으로 응답하고 상세 내용을 응답과 로그에 남기지 않는다."""
    # given
    add_raising_route(app, OperationalError("SELECT 1", {}, Exception(SECRET)))

    # when
    response = client.get("/raise")

    # then
    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"
    assert SECRET not in response.text
    assert "DB" in caplog.text
    assert SECRET not in caplog.text


def test_unexpected_error_returns_500_without_detail(
    app: FastAPI, client: TestClient
) -> None:
    """예상하지 못한 오류는 상세 내용 없이 500으로 응답한다."""
    # given
    add_raising_route(app, RuntimeError(SECRET))

    # when
    response = client.get("/raise")

    # then
    assert response.status_code == 500
    assert response.json() == {
        "code": "INTERNAL_SERVER_ERROR",
        "message": AppException.message,
    }
