"""Groq 구현(개발용)."""

import logging

import httpx

from backend.llm.client import (
    MAX_OUTPUT_TOKENS,
    LlmReply,
    Usage,
    parsed,
    retry_after,
    run_within,
    strict_schema,
)

MODEL = "openai/gpt-oss-120b"
BASE_URL = "https://api.groq.com"
logger = logging.getLogger(__name__)


class GroqClient:
    def __init__(self, api_key: str, base_url: str | None = None) -> None:
        self._api_key = api_key
        self._base_url = base_url or BASE_URL

    def complete(self, instructions, content, output_model, timeout) -> LlmReply:
        if not self._api_key:
            logger.warning("GROQ_API_KEY가 없습니다.")
            return LlmReply(failure="rejected")
        body = {
            "model": MODEL,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": content},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": output_model.__name__,
                    "strict": True,
                    "schema": strict_schema(output_model),
                },
            },
            "reasoning_effort": "medium",
            "max_completion_tokens": MAX_OUTPUT_TOKENS,
        }

        async def call() -> httpx.Response:
            async with httpx.AsyncClient(timeout=timeout) as client:
                return await client.post(
                    f"{self._base_url}/openai/v1/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                )

        try:
            response = run_within(call(), timeout)
        except (httpx.TransportError, TimeoutError):
            return LlmReply(failure="retryable")
        except Exception as error:  # noqa: BLE001
            logger.warning("LLM 호출 실패: %s", type(error).__name__)
            return LlmReply(failure="rejected")

        status = response.status_code
        header = response.headers.get("retry-after")
        if status == 429:
            wait = retry_after(header)
            return LlmReply(failure="retryable", rate_limited=True, retry_after=wait)
        if status >= 500:
            wait = retry_after(header) if header else None
            return LlmReply(failure="retryable", retry_after=wait)
        try:
            data = response.json()
            if status != 200:
                if status in (401, 403):
                    logger.warning("GROQ_API_KEY 인증에 실패했습니다.")
                # strict 스키마를 만족하지 못하면 400으로 온다.
                if (data.get("error") or {}).get("code") == "json_validate_failed":
                    return LlmReply(failure="invalid_output")
                return LlmReply(failure="rejected")
            choice = data["choices"][0]
            counts = data.get("usage") or {}
            usage = Usage(
                counts.get("prompt_tokens", 0), counts.get("completion_tokens", 0)
            )
            message = choice["message"]
            if choice["finish_reason"] != "stop" or message.get("refusal"):
                return LlmReply(failure="invalid_output", usage=usage)
            return parsed(output_model, message["content"] or "", usage)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return LlmReply(failure="invalid_output")
