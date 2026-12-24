from fastapi import status


class AppException(Exception):
    """애플리케이션 예외의 부모 클래스."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "INTERNAL_SERVER_ERROR"
    message: str = "서버 내부 오류가 발생했습니다."

    def __init__(self, message: str | None = None) -> None:
        if message is not None:
            self.message = message
        super().__init__(self.message)


class BadRequestException(AppException):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "BAD_REQUEST"
    message = "잘못된 요청입니다."


class NotFoundException(AppException):
    status_code = status.HTTP_404_NOT_FOUND
    code = "NOT_FOUND"
    message = "리소스를 찾을 수 없습니다."


class FileTooLargeException(AppException):
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    code = "FILE_TOO_LARGE"
    message = "파일이 허용된 크기를 넘습니다."


class UnsupportedFileException(AppException):
    status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    code = "UNSUPPORTED_FILE"
    message = "지원하지 않는 파일 형식입니다."


class UnreadableDocumentException(AppException):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "UNREADABLE_DOCUMENT"
    message = "문서를 읽을 수 없습니다."


class ServiceUnavailableException(AppException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "SERVICE_UNAVAILABLE"
    message = "서비스를 일시적으로 이용할 수 없습니다."


class MaskingFailedException(AppException):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "MASKING_FAILED"
    message = "개인정보를 가리지 못해 외부 AI 점검을 할 수 없습니다."
