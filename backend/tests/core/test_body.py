import json
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from backend.core.body import json_body
from backend.core.exception_handler import register_exception_handlers
from backend.document.review.schemas import AnalyzeRequest
from backend.tests.document.review_samples import client, request

LIMIT = 2 * 1024 * 1024

app = FastAPI()
register_exception_handlers(app)


@app.post("/review")
def _analyze(
    body: Annotated[AnalyzeRequest, Depends(json_body(AnalyzeRequest))],
) -> None:
    """AnalyzeRequest를 받는 테스트용 엔드포인트."""


@pytest.mark.parametrize("target", [client, TestClient(app)])
@pytest.mark.parametrize("chunked", [False, True])
def test_doc03_ac43_body_limit(target: TestClient, chunked: bool) -> None:
    """2MB는 읽고 1바이트 크면 길이 헤더가 없어도 413이다."""
    # given
    raw = json.dumps(request()).encode()
    exact = raw + b" " * (LIMIT - len(raw))

    # when
    responses = [
        target.post("/review", content=iter([body]) if chunked else body)
        for body in (exact, exact + b" ")
    ]

    # then
    assert [r.status_code for r in responses] == [200, 413]
    assert responses[1].json()["code"] == "FILE_TOO_LARGE"
    assert "너무 큽니다" in responses[1].json()["message"]
