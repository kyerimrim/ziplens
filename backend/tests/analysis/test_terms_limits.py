"""ANL-04 개수, 길이, 재시도, 제한 시간."""

import threading
import time

import pytest

from backend.analysis.terms.checker import run
from backend.core.config import settings
from backend.llm import LlmReply
from backend.tests.analysis.terms_samples import (
    PLAIN,
    FakeClient,
    FakeClock,
    FakeLaws,
    answer,
    check,
    codes,
    data,
    llm,
    reply,
)

RETRY = LlmReply(failure="retryable")


@pytest.fixture
def laws(monkeypatch):
    """가짜 법령."""
    return FakeLaws(monkeypatch)


def test_anl04_ac9_term_limit_and_concurrency(laws) -> None:
    """앞의 30개만 동시에 4개까지 판정하고 규칙은 모두 점검한다."""
    # given
    active, peak, lock = [0], [0], threading.Lock()

    def respond(term):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.01)
        with lock:
            active[0] -= 1
        return answer()

    client = FakeClient(respond)

    # when
    result = check(data(*[PLAIN] * 30, "갱신요구권을 포기한다."), client)

    # then
    assert len(client.contents) == 30 and 1 < peak[0] <= 4
    assert llm(result)[-1].reason_code == "TERM_LIMIT"
    assert result.signals[-2].rule_id == "TERM_RENEWAL"


def test_anl04_ac9_length_limit(laws) -> None:
    """2,000자는 판정하고 2,001자는 검색도 하지 않는다."""
    # given
    client = FakeClient()

    # when
    result = check(data("가" * 2000, "가" * 2001), client)

    # then
    assert codes(result) == ["LLM_NO_ISSUE", "TERM_TOO_LONG"]
    assert len(client.contents) == len(laws.searches) == 1


def test_anl04_ac9_settings_apply(laws, monkeypatch) -> None:
    """설정을 바꾸면 그 값이 적용된다."""
    # given
    monkeypatch.setattr(settings, "TERM_LLM_MAX_TERMS", 2)
    monkeypatch.setattr(settings, "TERM_LLM_MAX_CHARS", 10)
    monkeypatch.setattr(settings, "TERM_LLM_CONCURRENCY", 1)

    # when
    result = check(data("가" * 10, "가" * 11, "가"))

    # then
    assert codes(result) == ["LLM_NO_ISSUE", "TERM_TOO_LONG", "TERM_LIMIT"]


def test_anl04_ac26_empty_terms(laws) -> None:
    """빈 특약은 검색과 LLM 없이 보류한다."""
    # given
    client = FakeClient()

    # when
    result = check(data("", "   ", PLAIN), client)

    # then
    assert codes(result) == ["TERM_EMPTY", "TERM_EMPTY", "LLM_NO_ISSUE"]
    assert len(client.contents) == len(laws.searches) == 1
    assert codes(check(data("", " "))) == ["TERM_EMPTY", "TERM_EMPTY"]


@pytest.mark.parametrize(
    ("replies", "calls", "code"),
    [
        ([RETRY, RETRY], 2, "LLM_UNAVAILABLE"),
        ([RETRY, None], 2, "LLM_NO_ISSUE"),
        ([LlmReply(failure="rejected")], 1, "LLM_UNAVAILABLE"),
    ],
)
def test_anl04_ac10_retries_once(laws, replies, calls, code) -> None:
    """일시 실패만 1번 다시 시도하고 다른 특약은 그대로다."""
    # given
    queue = list(replies)
    client = FakeClient(
        lambda term: (queue.pop(0) or reply(answer())) if term == "둘째" else answer()
    )

    # when
    result = check(data("첫째", "둘째", "셋째"), client)

    # then
    assert codes(result) == ["LLM_NO_ISSUE", code, "LLM_NO_ISSUE"]
    assert client.terms.count("둘째") == calls
    if code == "LLM_UNAVAILABLE":
        assert "다시 분석" in result.signals[1].reason


@pytest.mark.parametrize(("wait", "requests"), [(20, 4), (500, 1)])
def test_anl04_ac29_rate_limit_blocks_all_terms(
    laws, monkeypatch, wait, requests
) -> None:
    """429의 대기 시간 동안 어떤 특약도 요청하지 않는다."""
    # given
    monkeypatch.setattr(settings, "TERM_LLM_CONCURRENCY", 1)
    clock, times = FakeClock(), []
    limited = LlmReply(failure="retryable", rate_limited=True, retry_after=wait)

    def respond(term):
        times.append(clock.now)
        return limited if len(times) == 1 else answer()

    # when
    result = check(data("첫째", "둘째", "셋째"), FakeClient(respond), clock)

    # then
    assert len(times) == requests
    if wait == 20:
        assert times == [0, 20, 20, 20]
        assert codes(result) == ["LLM_NO_ISSUE"] * 3
    else:
        assert codes(result) == ["LLM_UNAVAILABLE"] * 3
        assert clock.now == 0


def test_anl04_ac11_overall_time_limit(laws, monkeypatch) -> None:
    """끝난 결과는 유지하고 나머지는 TIME_LIMIT이며 새 작업을 시작하지 않는다."""
    # given
    monkeypatch.setattr(settings, "TERM_CHECK_TIMEOUT_SECONDS", 180)
    monkeypatch.setattr(settings, "TERM_LLM_CONCURRENCY", 1)
    clock = FakeClock()
    spend = {"첫째": 0, "둘째": 180}

    def respond(term):
        clock.sleep(spend[term])
        return answer()

    client = FakeClient(respond)

    # when
    result = check(data("첫째", "둘째", "셋째"), client, clock)

    # then
    assert codes(result) == ["LLM_NO_ISSUE", "TIME_LIMIT", "TIME_LIMIT"]
    assert client.terms == ["첫째", "둘째"]
    assert laws.searches == ["첫째", "둘째"]


def test_anl04_ac11_call_timeout_is_remaining_time(laws) -> None:
    """검색에 170초를 쓰면 호출은 남은 10초만 기다린다."""
    # given
    clock = FakeClock()
    hits = laws.hits

    def slow_search(query):
        clock.sleep(170)
        return hits

    laws.hits = slow_search
    client = FakeClient()

    # when
    check(data(PLAIN), client, clock)

    # then
    assert client.timeouts == [10]


def test_anl04_ac28_returns_without_waiting(laws, monkeypatch) -> None:
    """늦은 작업을 기다리지 않고 뒤늦은 결과는 버린다."""
    # given
    monkeypatch.setattr(settings, "TERM_CHECK_TIMEOUT_SECONDS", 1)
    hits = laws.hits

    def search(query):
        if query == "셋째":
            time.sleep(3)
        return hits

    laws.hits = search

    def respond(term):
        if term == "둘째":
            time.sleep(3)
        return answer()

    client = FakeClient(respond)

    # when
    started = time.monotonic()
    result = run(data("첫째", "둘째", "셋째"), client, time)
    elapsed = time.monotonic() - started
    snapshot = result.model_dump()
    lookups = len(laws.lookups)
    time.sleep(2.5)

    # then
    assert elapsed < 2
    assert codes(result) == ["LLM_NO_ISSUE", "TIME_LIMIT", "TIME_LIMIT"]
    assert result.model_dump() == snapshot
    assert "셋째" not in client.terms
    assert len(laws.lookups) == lookups
