import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from backend.common.response import ApiResponse


class Contract(BaseModel):
    deposit: int


@pytest.fixture
def app() -> FastAPI:
    return FastAPI()


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def test_model_data_is_wrapped_in_common_format(
    app: FastAPI, client: TestClient
) -> None:
    @app.get("/contract")
    def read_contract() -> ApiResponse[Contract]:
        return ApiResponse(data=Contract(deposit=1000))

    response = client.get("/contract")

    assert response.status_code == 200
    assert response.json() == {
        "code": "SUCCESS",
        "message": "요청이 성공했습니다.",
        "data": {"deposit": 1000},
    }


def test_empty_data_is_returned_as_null(app: FastAPI, client: TestClient) -> None:
    @app.get("/empty")
    def read_empty() -> ApiResponse[None]:
        return ApiResponse(data=None)

    response = client.get("/empty")

    assert response.status_code == 200
    assert response.json() == {
        "code": "SUCCESS",
        "message": "요청이 성공했습니다.",
        "data": None,
    }
