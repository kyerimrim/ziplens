"""LAW-01 테스트의 가짜 API 응답. 조문 내용은 가상이다."""

import httpx

from backend.law.schemas import LawData
from backend.law.snapshot import Snapshot, SnapshotArticle, SnapshotLaw

ACT = "주택임대차보호법"
DECREE = "주택임대차보호법 시행령"
CIVIL = "민법"


def unit(number: int, branch: int | None = None, **fields: object) -> dict:
    """조문단위 하나를 만든다. 내용을 주지 않으면 제목과 본문이 있는 조문이다."""
    label = f"제{number}조" + (f"의{branch}" if branch else "")
    data = {
        "조문번호": str(number),
        "조문여부": "조문",
        "조문제목": "가상 제목",
        "조문내용": f"{label}(가상 제목) {label}의 가상 내용",
        "조문시행일자": "20200101",
    }
    if branch:
        data["조문가지번호"] = str(branch)
    return data | fields


def civil_units() -> list[dict]:
    """민법의 조문. 수집 범위 밖의 조문도 섞는다."""
    return [unit(number) for number in (617, 618, 623, 654, 655)]


def body(name: str, units: list[dict], effective: str = "20200101") -> dict:
    """본문 조회 응답을 만든다."""
    return {
        "법령": {
            "기본정보": {"법령명_한글": name, "시행일자": effective},
            "조문": {"조문단위": units},
        }
    }


def bodies() -> dict[str, dict]:
    """3개 법령의 정상 응답."""
    return {
        ACT: body(ACT, [unit(1), unit(3), unit(3, 2)]),
        DECREE: body(DECREE, [unit(1), unit(8)]),
        CIVIL: body(CIVIL, civil_units()),
    }


def transport(
    responses: dict[str, object], requests: list[httpx.Request] | None = None
) -> httpx.MockTransport:
    """법령명마다 정해진 응답을 돌려준다. 값이 예외면 그 예외를 낸다."""
    names = list(responses)

    def handle(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        params = request.url.params
        if request.url.path.endswith("lawSearch.do"):
            name = params["query"]
            row = {
                "법령명한글": name,
                "법령일련번호": str(names.index(name)),
                "시행일자": "20200101",
            }
            return httpx.Response(200, json={"LawSearch": {"law": [row]}})
        found = responses[names[int(params["MST"])]]
        if isinstance(found, Exception):
            raise found
        return httpx.Response(200, json=found)

    return httpx.MockTransport(handle)


class FakeModel:
    """글의 길이로 벡터를 만들고 임베딩한 글을 기록한다."""

    def __init__(self, model_id: str = "A", dimension: int = 3) -> None:
        self.model_id = model_id
        self.dimension = dimension
        self.texts: list[str] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.texts += texts
        return [[float(len(t))] + [1.0] * (self.dimension - 1) for t in texts]


class FakeRepository:
    """자료를 메모리에 둔다."""

    def __init__(self, data: LawData | None = None) -> None:
        self.data = data or LawData(laws=[], articles=[])

    def read(self) -> LawData:
        return self.data

    def replace(self, data: LawData) -> None:
        self.data = data


def snapshot_of(collected: str = "2026-01-02", **articles: list[str]) -> Snapshot:
    """법령마다 `"제3조": 본문` 대신 조문번호 목록으로 작은 수집본을 만든다."""
    numbers = {
        ACT: articles.get("act", ["제1조", "제3조", "제3조의2"]),
        DECREE: articles.get("decree", ["제8조"]),
        CIVIL: articles.get("civil", ["제618조", "제623조", "제654조"]),
    }
    return Snapshot(
        collected_at=collected,
        laws=[
            SnapshotLaw(
                law_name=name,
                effective_date="2026-01-01",
                articles=[
                    SnapshotArticle(
                        article_number=n, title="제목", text=f"{name} {n} 본문"
                    )
                    for n in labels
                ],
            )
            for name, labels in numbers.items()
        ],
    )
