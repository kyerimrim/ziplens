import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError

from backend.exceptions.custom_exception import (
    AppException,
    BadRequestException,
    NotFoundException,
    ServiceUnavailableException,
)
from backend.exceptions.handler import register_exception_handlers

SECRET = "secret-value"


class Contract(BaseModel):
    deposit: int


@pytest.fixture
def app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def add_raising_route(app: FastAPI, exc: Exception) -> None:
    @app.get("/raise")
    def raise_exception() -> None:
        raise exc


@pytest.mark.parametrize(
    ("exc_class", "status_code", "code"),
    [
        (AppException, 500, "INTERNAL_SERVER_ERROR"),
        (BadRequestException, 400, "BAD_REQUEST"),
        (NotFoundException, 404, "NOT_FOUND"),
        (ServiceUnavailableException, 503, "SERVICE_UNAVAILABLE"),
    ],
)
def test_app_exception_returns_common_format(
    app: FastAPI,
    client: TestClient,
    exc_class: type[AppException],
    status_code: int,
    code: str,
) -> None:
    add_raising_route(app, exc_class())

    response = client.get("/raise")

    assert response.status_code == status_code
    assert response.json() == {"code": code, "message": exc_class.message}


def test_app_exception_message_can_be_overridden(
    app: FastAPI, client: TestClient
) -> None:
    add_raising_route(app, NotFoundException("문서를 찾을 수 없습니다."))

    response = client.get("/raise")

    assert response.json() == {
        "code": "NOT_FOUND",
        "message": "문서를 찾을 수 없습니다.",
    }


def test_validation_error_returns_fields_without_input(
    app: FastAPI, client: TestClient
) -> None:
    @app.post("/contracts")
    def create_contract(contract: Contract) -> None: ...

    response = client.post("/contracts", json={"deposit": SECRET})

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["errors"] == [{"field": "body.deposit", "reason": "int_parsing"}]
    assert SECRET not in response.text


def test_unknown_url_returns_common_format(client: TestClient) -> None:
    response = client.get("/unknown")

    assert response.status_code == 404
    assert response.json() == {"code": "NOT_FOUND", "message": "Not Found"}


def test_wrong_method_returns_common_format_with_headers(
    app: FastAPI, client: TestClient
) -> None:
    @app.get("/only-get")
    def only_get() -> None: ...

    response = client.post("/only-get")

    assert response.status_code == 405
    assert response.json() == {
        "code": "METHOD_NOT_ALLOWED",
        "message": "Method Not Allowed",
    }
    assert response.headers["allow"] == "GET"


def test_db_operational_error_returns_503_without_detail(
    app: FastAPI, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    add_raising_route(app, OperationalError("SELECT 1", {}, Exception(SECRET)))

    response = client.get("/raise")

    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"
    assert SECRET not in response.text
    assert "DB" in caplog.text
    assert SECRET not in caplog.text


def test_unexpected_error_returns_500_without_detail(
    app: FastAPI, client: TestClient
) -> None:
    add_raising_route(app, RuntimeError(SECRET))

    response = client.get("/raise")

    assert response.status_code == 500
    assert response.json() == {
        "code": "INTERNAL_SERVER_ERROR",
        "message": AppException.message,
    }
