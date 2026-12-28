"""실제 LLM과 법령 DB로 평가한다. 끝난 특약은 건너뛰고 이어서 실행한다.

uv run python -m backend.analysis.terms.evaluation.run tune|final
"""

import argparse
import json
import time
from datetime import date
from pathlib import Path

from backend.analysis.schemas import ContractFields, ContractParty, Field, SpecialTerm
from backend.analysis.terms.checker import run
from backend.analysis.terms.evaluation import dataset, metrics
from backend.core.config import settings
from backend.core.signals import SignalStatus
from backend.document.review.schemas import AnalysisInput
from backend.law import service
from backend.llm import LLMClient, claude, get_client, groq

OUTPUT = Path("outputs/anl04")


class Measured:
    """호출 시간과 토큰을 재는 LLMClient."""

    def __init__(self, inner: LLMClient) -> None:
        self.inner = inner
        self.seconds: list[float] = []
        self.input_tokens = self.output_tokens = 0

    def complete(self, instructions, content, output_model, timeout):
        started = time.monotonic()
        reply = self.inner.complete(instructions, content, output_model, timeout)
        self.seconds.append(time.monotonic() - started)
        self.input_tokens += reply.usage.input_tokens
        self.output_tokens += reply.usage.output_tokens
        return reply


def _input(text: str) -> AnalysisInput:
    """확인하고 승인한 가상 특약 하나. 이름과 주소는 설명 검사에만 쓴다."""
    address = Field[str](value="가상특별시 가상구 가상로 1", confirmed=True)
    empty = Field()
    terms = [SpecialTerm(number=1, text=text)]
    landlord = ContractParty(
        party_id="landlord-1", name=Field[str](value="홍길동", confirmed=True)
    )
    contract = ContractFields(
        property_address=address,
        landlords=[landlord],
        tenants=[],
        agents=[],
        deposit=empty,
        monthly_rent=empty,
        start_date=empty,
        end_date=empty,
        contract_date=empty,
        special_terms=Field(value=terms, confirmed=True),
        unreadable_pages=[],
    )
    return AnalysisInput(
        contract=contract,
        registry=None,
        identity_matches=[],
        pending_fields=[],
        approved_terms=terms,
        block_reason=None,
    )


def evaluate(term: dataset.EvalTerm, client: LLMClient) -> metrics.Record:
    measured = Measured(client)
    started = time.monotonic()
    result = run(_input(term.text), measured, time)
    seconds = time.monotonic() - started

    judged = next(s for s in result.signals if s.rule_id == "TERM_LLM")
    trace = result.llm_traces.get(judged.signal_id)
    if trace:
        verdict = trace.verdict
    else:
        verdict = "invalid" if judged.reason_code == "LLM_INVALID_OUTPUT" else None
    if any(s.status == SignalStatus.CHECK for s in result.signals):
        final = "needs_check"
    else:
        final = "no_issue" if judged.status == SignalStatus.NONE else "hold"
    # 가짜 인용 확인: 담긴 조문은 모두 저장된 원문과 같아야 한다.
    unverified = sum(
        service.find_article(a.law_name, a.article_number) != a
        for s in result.signals
        for a in s.articles
    )
    return metrics.Record(
        id=term.id,
        expected_rule_ids=term.expected_rule_ids,
        expected_verdict=term.expected_verdict,
        rule_ids=[s.rule_id for s in result.signals if s.rule_id != "TERM_LLM"],
        llm_verdict=verdict,
        final_verdict=final,
        initial_status=result.initial_statuses[judged.signal_id],
        reason_code=judged.reason_code,
        citation_count=trace.citation_count if trace else 0,
        verified_count=trace.verified_count if trace else 0,
        unverified_articles=unverified,
        call_seconds=measured.seconds,
        seconds=seconds,
        input_tokens=measured.input_tokens,
        output_tokens=measured.output_tokens,
    )


def run_split(
    split: str, client: LLMClient, path: Path, interval: float = 0
) -> list[metrics.Record]:
    """끝난 결과를 파일에 더한다. 응답을 받지 못한 특약은 다음에 다시 실행한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text("utf-8").splitlines() if path.exists() else []
    records = {r.id: r for r in map(metrics.Record.model_validate_json, lines)}
    for term in dataset.load():
        if term.split != split or term.id in records:
            continue
        record = evaluate(term, client)
        if record.llm_verdict is None:
            print(f"{term.id}: {record.reason_code} (저장하지 않음)")
        else:
            records[term.id] = record
            with path.open("a", encoding="utf-8") as file:
                file.write(record.model_dump_json() + "\n")
        time.sleep(interval)
    return list(records.values())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=["tune", "final"])
    parser.add_argument("--interval", type=float, default=20, help="특약 사이의 초")
    args = parser.parse_args()
    provider = settings.LLM_PROVIDER
    path = OUTPUT / f"{args.split}-{provider}.jsonl"
    records = run_split(args.split, get_client(), path, args.interval)
    report = {
        "date": date.today().isoformat(),
        "model": groq.MODEL if provider == "groq" else claude.MODEL,
        "settings": {
            name: getattr(settings, name)
            for name in type(settings).model_fields
            if name.startswith(("TERM_", "LLM_", "LAW_TOP", "LAW_MIN"))
        },
        **metrics.measure(records),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
