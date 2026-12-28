"""요청 본문을 한도까지만 읽는다."""

from collections.abc import AsyncGenerator, Awaitable, Callable

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

from backend.core.exceptions import FileTooLargeException

MAX_JSON_BYTES = 2 * 1024 * 1024
JSON_TOO_LARGE = "검토 내용이 너무 큽니다. 특약이나 항목을 줄여 주세요."


async def limited_stream(
    request: Request, limit: int, message: str
) -> AsyncGenerator[bytes]:
    """한도를 넘는 순간 읽기를 멈추고 거부한다. Content-Length는 믿지 않는다."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise FileTooLargeException(message)
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise FileTooLargeException(message)
        yield chunk


def json_body[T: BaseModel](model: type[T]) -> Callable[[Request], Awaitable[T]]:
    """2MB까지 읽어 모델로 바꾸는 의존성을 만든다."""

    async def dependency(request: Request) -> T:
        stream = limited_stream(request, MAX_JSON_BYTES, JSON_TOO_LARGE)
        raw = b"".join([chunk async for chunk in stream])
        try:
            return model.model_validate_json(raw)
        except ValidationError as error:
            # 입력값이 예외에 남지 않게 위치와 종류만 넘긴다.
            raise RequestValidationError(
                error.errors(
                    include_input=False, include_context=False, include_url=False
                )
            ) from None

    return dependency
