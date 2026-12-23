import logging
from http import HTTPStatus

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from backend.exceptions.custom_exception import (
    AppException,
    ServiceUnavailableException,
)

logger = logging.getLogger(__name__)


def handle_app_exception(request: Request, exc: AppException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message},
    )


def handle_validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    # 개인정보가 노출되지 않도록 입력값(input)은 응답에 넣지 않는다.
    errors = [
        {"field": ".".join(map(str, error["loc"])), "reason": error["type"]}
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "code": "VALIDATION_ERROR",
            "message": "입력값이 올바르지 않습니다.",
            "errors": errors,
        },
    )


def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": HTTPStatus(exc.status_code).name, "message": exc.detail},
        headers=exc.headers,
    )


def handle_db_error(request: Request, exc: OperationalError) -> JSONResponse:
    # 예외 메시지에 SQL 파라미터가 담길 수 있어 고정 문구만 남긴다.
    logger.error("DB 작업에 실패했습니다.")
    return handle_app_exception(request, ServiceUnavailableException())


def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    return handle_app_exception(request, AppException())


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppException, handle_app_exception)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(HTTPException, handle_http_exception)
    app.add_exception_handler(OperationalError, handle_db_error)
    app.add_exception_handler(Exception, handle_unexpected_error)
