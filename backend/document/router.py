"""/extract와 /review의 HTTP 입출력."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from backend.core.body import json_body, limited_stream
from backend.core.exceptions import AppException, BadRequestException
from backend.core.response import ApiResponse
from backend.document.review import extraction, service
from backend.document.review.schemas import (
    ExtractResponse,
    ReviewRequest,
    ReviewResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_UPLOAD_BYTES = 100 * 1024 * 1024
UPLOAD_TOO_LARGE = "한 번에 올릴 수 있는 크기는 모두 합쳐 100MB입니다."


class _MemoryParser(MultiPartParser):
    """업로드를 디스크의 임시 파일로 옮기지 않는다."""

    spool_max_size = MAX_UPLOAD_BYTES


@contextmanager
def _guard() -> Iterator[None]:
    """예상하지 못한 예외의 메시지가 콘솔에 남지 않게 고정 문구로 바꾼다."""
    try:
        yield
    except AppException:
        raise
    except Exception:  # noqa: BLE001
        logger.error("문서 검토 처리에 실패했습니다.")
        raise AppException() from None


async def _read_files(request: Request) -> tuple[list[bytes], list[bytes]]:
    if not request.headers.get("content-type", "").startswith("multipart/"):
        return [], []
    stream = limited_stream(request, MAX_UPLOAD_BYTES, UPLOAD_TOO_LARGE)
    try:
        form = await _MemoryParser(request.headers, stream).parse()
    except MultiPartException:
        raise BadRequestException("업로드 형식이 올바르지 않습니다.") from None
    contract: list[bytes] = []
    registry: list[bytes] = []
    for name, files in (("contract_files", contract), ("registry_files", registry)):
        for item in form.getlist(name):
            if isinstance(item, UploadFile):
                files.append(await item.read())
    await form.close()
    return contract, registry


@router.post("/extract")
async def extract(request: Request) -> ApiResponse[ExtractResponse]:
    with _guard():
        contract, registry = await _read_files(request)
        result = await run_in_threadpool(extraction.extract, contract, registry)
        return ApiResponse(data=result)


@router.post("/review")
def review(
    body: Annotated[ReviewRequest, Depends(json_body(ReviewRequest))],
) -> ApiResponse[ReviewResponse]:
    with _guard():
        return ApiResponse(data=service.review(body))
