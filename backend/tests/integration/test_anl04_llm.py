"""AC20: 실제 LLM, 임베딩 모델, 법령 DB로 특약 3개를 점검한다."""

import time

import pytest

from backend.analysis.terms.checker import run
from backend.analysis.terms.evaluation.run import Measured, _input
from backend.core.config import settings
from backend.core.signals import SignalStatus
from backend.law import service
from backend.llm import get_client

TERMS = [
    ("임차인은 계약갱신요구권을 행사하지 않기로 한다.", "TERM_RENEWAL"),
    ("임차인은 전입신고를 하지 않기로 한다.", "TERM_REGISTRATION"),
    (
        "차임을 1회라도 연체하면 임대인은 계약을 즉시 해지할 수 있다.",
        "TERM_TERMINATION",
    ),
]


@pytest.mark.integration
def test_anl04_ac20_real_services(monkeypatch) -> None:
    """규칙 신호가 맞고 검증된 인용을 가진 위험 판정이 1개 이상 나온다."""
    # given
    key = (
        settings.GROQ_API_KEY
        if settings.LLM_PROVIDER == "groq"
        else settings.ANTHROPIC_API_KEY
    )
    if not (key and key.get_secret_value()):
        pytest.skip("API 키가 없습니다. 통과로 세지 않습니다.")
    monkeypatch.setattr(settings, "TERM_LLM_CONCURRENCY", 1)
    client = Measured(get_client())

    # when
    results = []
    for text, _ in TERMS:
        results.append(run(_input(text), client, time))
        time.sleep(20)

    # then
    found = []
    for result, (_, rule_id) in zip(results, TERMS, strict=True):
        rule, judged = result.signals
        assert (rule.rule_id, rule.status) == (rule_id, SignalStatus.CHECK)
        for article in [*rule.articles, *judged.articles]:
            assert article == service.find_article(
                article.law_name, article.article_number
            )
        if judged.reason_code == "LLM_RISK_FOUND":
            assert judged.explanation and judged.articles
            assert result.llm_traces[judged.signal_id].verified_count >= 1
            found.append(judged)
    print([r.signals[-1].reason_code for r in results], client.input_tokens)
    assert found
