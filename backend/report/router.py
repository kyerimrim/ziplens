"""/analyze의 HTTP 입출력."""

from typing import Annotated

from fastapi import APIRouter, Depends

from backend.core.body import json_body
from backend.core.response import ApiResponse
from backend.document.review.schemas import AnalyzeRequest
from backend.report import service
from backend.report.schemas import AnalyzeResponse

router = APIRouter()


@router.post("/analyze")
def analyze(
    body: Annotated[AnalyzeRequest, Depends(json_body(AnalyzeRequest))],
) -> ApiResponse[AnalyzeResponse]:
    return ApiResponse(data=service.analyze(body))
