"""ANL-04 AC19: 두 구현과 가짜 HTTP 서버를 거쳐 모든 코드를 내며 비노출을 확인한다."""

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backend.core.config import settings
from backend.core.exceptions import ServiceUnavailableException
from backend.llm.claude import ClaudeClient
from backend.llm.groq import GroqClient
from backend.tests.analysis import check_samples
from backend.tests.analysis.terms_samples import (
    ACT,
    RENEWAL,
    FakeClock,
    FakeLaws,
    answer,
    check,
    cite,
    data,
)

MARKER = "표식QZX"
KEY = "test-key-QZX"

OUTPUTS = {
    "위험": answer("needs_check"),
    "문제없음": answer(),
    "모름": answer("unsure"),
    "형식": {"verdict": MARKER},
    "인용": answer(citations=[cite(quote=f"{MARKER} 원문에 없는 구절입니다")]),
    "설명": answer(explanation=f"{MARKER} {ACT} 제99조"),
    "갱신": answer(),
}


def _envelope(provider: str, text: str) -> dict:
    if provider == "claude":
        return {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-haiku-5-5",
            "content": [{"type": "text", "text": text}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
    message = {"content": text}
    return {"choices": [{"message": message, "finish_reason": "stop"}]}


@pytest.fixture(params=[("claude", ClaudeClient), ("groq", GroqClient)])
def client(request):
    """특약의 낱말에 따라 응답하는 가짜 서버에 연결한 실제 구현."""
    provider, make = request.param

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            term = json.loads(body["messages"][-1]["content"])["special_term"]
            word = next((w for w in OUTPUTS if w in term), None)
            status = 200 if word else 500
            payload = (
                _envelope(provider, json.dumps(OUTPUTS[word]))
                if word
                else {"error": {"message": MARKER}}
            )
            raw = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield make(KEY, base_url=f"http://127.0.0.1:{server.server_port}")
    server.shutdown()
    server.server_close()


def test_anl04_ac19_all_codes_without_leak(
    client, monkeypatch, caplog, capsys, tmp_path
) -> None:
    """모든 코드가 나오는 실행에서 표식과 키가 로그·콘솔·사유에 없다."""
    # given
    monkeypatch.chdir(tmp_path)
    caplog.set_level(logging.DEBUG)
    laws = FakeLaws(monkeypatch)
    words = [*OUTPUTS, "장애"]
    terms = [f"{MARKER} {word}" for word in words]
    terms[words.index("갱신")] += " " + RENEWAL
    results = []

    def run(input_data, clock=None):
        before = input_data.model_copy(deep=True)
        results.append(check(input_data, client, clock))
        assert input_data == before

    # when
    run(data(*terms, "", f"{MARKER}" + "가" * 2000))
    run(data(f"{MARKER} 문제없음", confirmed=False))
    run(data(MARKER, approved=None))
    run(data())
    no_contract = data().model_copy(update={"contract": None})
    run(no_contract)
    fields = data().contract.model_copy(
        update={"special_terms": check_samples.value(None)}
    )
    run(data().model_copy(update={"contract": fields}))
    with monkeypatch.context() as patch:
        patch.setattr(settings, "TERM_LLM_MAX_TERMS", 1)
        run(data(f"{MARKER} 문제없음", MARKER))

    def broken(query):
        raise ServiceUnavailableException(MARKER)

    for hits in (broken, []):
        laws.hits = hits
        run(data(MARKER))
    clock = FakeClock()
    laws.hits = lambda query: clock.sleep(180) or []
    run(data(MARKER), clock)

    # then
    signals = [s for result in results for s in result.signals]
    assert {s.reason_code for s in signals} == {
        "TERM_RISK_FOUND",
        "LLM_RISK_FOUND",
        "LLM_NO_ISSUE",
        "NO_TERMS",
        "DOCUMENT_MISSING",
        "FIELD_MISSING",
        "FIELD_UNCONFIRMED",
        "EXTERNAL_BLOCKED",
        "TERM_LIMIT",
        "TERM_EMPTY",
        "TERM_TOO_LONG",
        "TIME_LIMIT",
        "LAW_UNAVAILABLE",
        "NO_RELATED_ARTICLE",
        "LLM_UNAVAILABLE",
        "LLM_INVALID_OUTPUT",
        "LLM_UNSURE",
        "CITATION_UNVERIFIED",
        "EXPLANATION_UNVERIFIED",
        "JUDGEMENT_CONFLICT",
    }
    out = capsys.readouterr()
    everything = caplog.text + out.out + out.err + "".join(s.reason for s in signals)
    assert MARKER not in everything and KEY not in everything
    assert list(tmp_path.iterdir()) == []
