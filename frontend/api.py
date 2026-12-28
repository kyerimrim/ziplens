"""백엔드 HTTP 호출. 오류는 화면에 보여 줄 문구로 바꾼다 (R15, E12)."""

import httpx

BASE_URL = "http://127.0.0.1:8000"
TIMEOUT = 600
UNREACHABLE = "서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요."


class ApiError(Exception):
    """화면에 그대로 보여 줄 수 있는 실패."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _client() -> httpx.Client:
    # 문서가 프록시를 거치지 않게 환경 변수의 프록시 설정을 쓰지 않는다.
    return httpx.Client(base_url=BASE_URL, timeout=TIMEOUT, trust_env=False)


def _post(path: str, **kwargs: object) -> dict:
    try:
        with _client() as client:
            response = client.post(path, **kwargs)
        body = response.json()
    except (httpx.HTTPError, ValueError):
        raise ApiError(UNREACHABLE) from None
    if response.status_code != 200:
        raise ApiError(body.get("message", UNREACHABLE))
    return body["data"]


def extract(files: dict[str, list[tuple[str, bytes]]]) -> dict:
    """files는 'contract', 'registry'별 (파일 이름, 내용) 목록이다."""
    return _post(
        "/extract",
        files=[
            (f"{kind}_files", file) for kind, items in files.items() for file in items
        ],
    )


def review(body: dict) -> dict:
    return _post("/review", json=body)


def analyze(body: dict) -> dict:
    """body는 AnalyzeRequest 모양이다."""
    return _post("/analyze", json=body)
