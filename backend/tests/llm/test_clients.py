"""두 제공자 구현을 로컬 가짜 HTTP 서버로 확인한다."""

import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backend import llm
from backend.analysis.schemas import LlmTermJudgement
from backend.core.config import settings
from backend.llm.claude import ClaudeClient
from backend.llm.groq import GroqClient

MARKER = "표식QZX"
KEY = "test-key-QZX"
GOOD = json.dumps({"verdict": "no_issue", "explanation": "확인", "citations": []})


def _claude(text: str, stop: str) -> dict:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": text}],
        "stop_reason": {"ok": "end_turn", "refusal": "refusal", "cut": "max_tokens"}[
            stop
        ],
        "stop_sequence": None,
        "usage": {"input_tokens": 7, "output_tokens": 3},
    }


def _groq(text: str, stop: str) -> dict:
    message = {"content": text, "refusal": "no" if stop == "refusal" else None}
    finish = "length" if stop == "cut" else "stop"
    return {
        "choices": [{"message": message, "finish_reason": finish}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 3},
    }


PROVIDERS = {"claude": (ClaudeClient, _claude), "groq": (GroqClient, _groq)}


@pytest.fixture(params=PROVIDERS)
def server(request):
    """상황을 골라 응답하는 가짜 서버와 그 제공자의 클라이언트."""
    state = {"case": "ok", "requests": 0, "body": None}
    make, shape = PROVIDERS[request.param]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            state["requests"] += 1
            length = int(self.headers["Content-Length"])
            state["body"] = json.loads(self.rfile.read(length))
            case = state["case"]
            if case == "drop":
                self.close_connection = True
                return
            if case == "slow":
                time.sleep(1)
            status, extra = 200, {}
            if case in ("401", "429", "500"):
                status, body = int(case), {"error": {"message": MARKER}}
                if case == "429":
                    extra = {"retry-after": "7"}
            elif case == "badjson":
                body = shape(f"{MARKER} 아님", "ok")
            else:
                body = shape(GOOD, case if case in ("refusal", "cut") else "ok")
            raw = json.dumps(body).encode()
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                for name, value in extra.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(raw)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{http.server_port}"
    yield state, lambda key=KEY: make(key, base_url=url)
    http.shutdown()
    http.server_close()


@pytest.mark.parametrize(
    ("case", "failure"),
    [
        ("ok", None),
        ("slow", "retryable"),
        ("drop", "retryable"),
        ("401", "rejected"),
        ("429", "retryable"),
        ("500", "retryable"),
        ("refusal", "invalid_output"),
        ("cut", "invalid_output"),
        ("badjson", "invalid_output"),
    ],
)
def test_anl04_ac10_one_request_and_classification(
    server, caplog, case, failure
) -> None:
    """어느 상황이든 요청은 1번이고 본문과 키는 로그에 남지 않는다."""
    # given
    state, client = server
    state["case"] = case
    caplog.set_level(logging.DEBUG)

    # when
    reply = client().complete(
        "지시", f"{MARKER} 특약", LlmTermJudgement, 0.5 if case == "slow" else 10
    )

    # then
    assert reply.failure == failure
    assert state["requests"] == 1
    assert reply.rate_limited == (case == "429")
    assert reply.retry_after == (7 if case == "429" else None)
    assert MARKER not in caplog.text and KEY not in caplog.text
    assert MARKER not in str(reply)
    if case == "ok":
        assert reply.output.verdict == "no_issue"
        assert reply.usage == (7, 3)
        assert '"additionalProperties": false' in json.dumps(state["body"])


def test_anl04_ac10_missing_key_sends_nothing(server) -> None:
    """키가 없으면 요청하지 않는다."""
    # given
    state, client = server

    # when
    reply = client("").complete("지시", "특약", LlmTermJudgement, 5)

    # then
    assert reply.failure == "rejected" and state["requests"] == 0


@pytest.mark.parametrize(
    ("provider", "kind"), [("claude", ClaudeClient), ("groq", GroqClient)]
)
def test_anl04_ac19_provider_is_chosen_by_setting(monkeypatch, provider, kind) -> None:
    """설정한 구현만 고른다."""
    # given
    monkeypatch.setattr(settings, "LLM_PROVIDER", provider)

    # when / then
    assert type(llm.get_client()) is kind
