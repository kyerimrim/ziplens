from pydantic import BaseModel


class ApiResponse[T](BaseModel):
    """성공 응답의 공통 형식."""

    code: str = "SUCCESS"
    message: str = "요청이 성공했습니다."
    data: T
