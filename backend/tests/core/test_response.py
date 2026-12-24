import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from backend.core.response import ApiResponse


class Contract(BaseModel):
    deposit: int


@pytest.fixture
def app() -> FastAPI:
    """빈 FastAPI 앱을 만든다."""
    return FastAPI()


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """앱에 요청을 보내는 테스트 클라이언트를 만든다."""
    return TestClient(app)


def test_model_data_is_wrapped_in_common_format(
    app: FastAPI, client: TestClient
) -> None:
    """모델 데이터를 공통 응답 형식으로 감싸 반환한다."""

    # given
    @app.get("/contract")
    def read_contract() -> ApiResponse[Contract]:
        return ApiResponse(data=Contract(deposit=1000))

    # when
    response = client.get("/contract")

    # then
    assert response.status_code == 200
    assert response.json() == {
        "code": "SUCCESS",
        "message": "요청이 성공했습니다.",
        "data": {"deposit": 1000},
    }


def test_empty_data_is_returned_as_null(app: FastAPI, client: TestClient) -> None:
    """데이터가 없으면 data를 null로 반환한다."""

    # given
    @app.get("/empty")
    def read_empty() -> ApiResponse[None]:
        return ApiResponse(data=None)

    # when
    response = client.get("/empty")

    # then
    assert response.status_code == 200
    assert response.json() == {
        "code": "SUCCESS",
        "message": "요청이 성공했습니다.",
        "data": None,
    }
