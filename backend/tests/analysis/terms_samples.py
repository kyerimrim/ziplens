"""ANL-04 테스트의 가상 입력, 가짜 LLM, 가짜 법령, 가짜 시계."""

import json
import threading

from backend.analysis.schemas import LlmTermJudgement, SpecialTerm
from backend.analysis.terms.checker import run
from backend.document.review import pending
from backend.document.review.schemas import AnalysisInput
from backend.law import service
from backend.law.schemas import LawArticle, LawSearchHit, LawSearchResult
from backend.law.statutes import ACT, CIVIL
from backend.llm import LlmReply
from backend.tests.analysis.check_samples import contract, registry, value

PLAIN = "임차인은 실내에서 흡연하지 않는다."
RENEWAL = "임차인은 계약갱신요구권을 포기한다."
BODY = "본문으로서 임차인의 권리를 보호하는 내용을 정한다."


def article(law: str = ACT, number: str = "제6조의3") -> LawArticle:
    """인용할 수 있는 가짜 조문."""
    return LawArticle(
        law_name=law,
        article_number=number,
        title="가상",
        text=f"{number}(가상)\n① {law} {number} {BODY}",
        effective_date="2026-01-01",
        collected_at="2026-12-29",
        source_url="https://example.invalid",
    )


def cite(law: str = ACT, number: str = "제6조의3", quote: str | None = None) -> dict:
    """인용 하나. 구절을 주지 않으면 올바른 구절이다."""
    return {
        "law_name": law,
        "article_number": number,
        "quote": quote or f"{law} {number} {BODY}"[:30],
    }


def answer(verdict: str = "no_issue", explanation=None, citations=None) -> dict:
    """LLM 출력의 모양."""
    return {
        "verdict": verdict,
        "explanation": explanation or f"{ACT} 제6조의3의 내용을 확인하세요.",
        "citations": [cite()] if citations is None else citations,
    }


def reply(output: dict) -> LlmReply:
    """제공자 구현처럼 형식을 검증한 응답."""
    from backend.llm.client import Usage, parsed

    return parsed(LlmTermJudgement, json.dumps(output), Usage(10, 5))


class FakeClient:
    """특약을 받아 정해진 응답을 돌려주고 보낸 글을 남긴다."""

    def __init__(self, respond=None) -> None:
        self.respond = respond or (lambda term: answer())
        self.contents: list[str] = []
        self.timeouts: list[float] = []
        self.instructions: set[str] = set()

    @property
    def terms(self) -> list[str]:
        return [json.loads(c)["special_term"] for c in self.contents]

    def complete(self, instructions, content, output_model, timeout) -> LlmReply:
        self.instructions.add(instructions)
        self.contents.append(content)
        self.timeouts.append(timeout)
        result = self.respond(json.loads(content)["special_term"])
        return result if isinstance(result, LlmReply) else reply(result)


class FakeLaws:
    """검색 결과와 조문 조회를 바꾸고 호출을 센다."""

    def __init__(self, monkeypatch, hits=None) -> None:
        self.hits = [article()] if hits is None else hits
        self.searches: list[str] = []
        self.lookups: list[tuple[str, str]] = []
        self.find = article
        monkeypatch.setattr(service, "search_laws", self._search)
        monkeypatch.setattr(service, "find_article", self._find)

    def _search(self, request) -> LawSearchResult:
        self.searches.append(request.query)
        hits = self.hits(request.query) if callable(self.hits) else self.hits
        return LawSearchResult(
            hits=[LawSearchHit(article=a, match_type="semantic") for a in hits],
            missing_references=[],
        )

    def _find(self, law_name, number):
        self.lookups.append((law_name, number))
        return self.find(law_name, number)


class FakeClock:
    """sleep과 advance로만 흐르는 시계."""

    def __init__(self) -> None:
        self.now = 0.0
        self._lock = threading.Lock()

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        with self._lock:
            self.now += seconds


def data(
    *texts: str,
    confirmed: bool = True,
    approved: list[str] | None | bool = True,
    block: str | None = None,
    unreadable: list[int] | None = None,
) -> AnalysisInput:
    """특약을 담은 분석 입력. approved가 True면 검토용과 같은 글을 승인한다."""
    terms = [SpecialTerm(number=n, text=t) for n, t in enumerate(texts, 1)]
    fields = contract().model_copy(
        update={
            "special_terms": value(terms, confirmed),
            "unreadable_pages": unreadable or [],
        }
    )
    registry_fields = registry()
    if approved is True:
        approved = list(texts)
    return AnalysisInput(
        contract=fields,
        registry=registry_fields,
        identity_matches=[],
        pending_fields=pending.compute(fields, registry_fields),
        approved_terms=None
        if approved is None
        else [SpecialTerm(number=n, text=t) for n, t in enumerate(approved, 1)],
        block_reason=block,
    )


def check(input_data: AnalysisInput, client=None, clock=None):
    """가짜 클라이언트와 시계로 점검한다."""
    return run(input_data, client or FakeClient(), clock or FakeClock())


def codes(result) -> list[str]:
    return [s.reason_code for s in result.signals]


def llm(result) -> list:
    return [s for s in result.signals if s.rule_id == "TERM_LLM"]


__all__ = ["ACT", "CIVIL"]
