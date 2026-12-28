"""LLM 어댑터. `LLM_PROVIDER`로 구현을 고르며 자동으로 바꾸지 않는다."""

import logging

from backend.core.config import settings
from backend.llm.claude import ClaudeClient
from backend.llm.client import LLMClient, LlmReply
from backend.llm.groq import GroqClient

# 로그 수준이 DEBUG이면 SDK와 HTTP 라이브러리가 요청 본문을 남긴다.
for _name in ("anthropic", "httpx", "httpx2", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)


def get_client() -> LLMClient:
    if settings.LLM_PROVIDER == "groq":
        key, client = settings.GROQ_API_KEY, GroqClient
    else:
        key, client = settings.ANTHROPIC_API_KEY, ClaudeClient
    return client(key.get_secret_value() if key else "")


__all__ = ["LLMClient", "LlmReply", "get_client"]
