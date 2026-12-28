"""Claude 구현. SDK의 자체 재시도는 끈다."""

import logging

import anthropic

from backend.llm.client import (
    MAX_OUTPUT_TOKENS,
    LlmReply,
    Usage,
    parsed,
    retry_after,
    run_within,
    strict_schema,
)

MODEL = "claude-haiku-5-5"
logger = logging.getLogger(__name__)


class ClaudeClient:
    def __init__(self, api_key: str, base_url: str | None = None) -> None:
        self._api_key = api_key
        self._base_url = base_url

    def complete(self, instructions, content, output_model, timeout) -> LlmReply:
        if not self._api_key:
            logger.warning("ANTHROPIC_API_KEY가 없습니다.")
            return LlmReply(failure="rejected")

        async def call():
            async with anthropic.AsyncAnthropic(
                api_key=self._api_key,
                base_url=self._base_url,
                max_retries=0,
                timeout=timeout,
            ) as client:
                return await client.messages.create(
                    model=MODEL,
                    max_tokens=MAX_OUTPUT_TOKENS,
                    system=instructions,
                    messages=[{"role": "user", "content": content}],
                    output_config={
                        "effort": "medium",
                        "format": {
                            "type": "json_schema",
                            "schema": strict_schema(output_model),
                        },
                    },
                )

        try:
            message = run_within(call(), timeout)
        except anthropic.RateLimitError as error:
            wait = retry_after(error.response.headers.get("retry-after"))
            return LlmReply(failure="retryable", rate_limited=True, retry_after=wait)
        except (anthropic.APIConnectionError, TimeoutError):
            return LlmReply(failure="retryable")
        except anthropic.APIStatusError as error:
            if error.status_code >= 500:
                header = error.response.headers.get("retry-after")
                wait = retry_after(header) if header else None
                return LlmReply(failure="retryable", retry_after=wait)
            if error.status_code in (401, 403):
                logger.warning("ANTHROPIC_API_KEY 인증에 실패했습니다.")
            return LlmReply(failure="rejected")
        except Exception as error:  # noqa: BLE001
            # 원래 예외에는 본문이 담길 수 있어 종류만 남긴다.
            logger.warning("LLM 응답 해석 실패: %s", type(error).__name__)
            return LlmReply(failure="invalid_output")

        usage = Usage(message.usage.input_tokens, message.usage.output_tokens)
        if message.stop_reason != "end_turn":
            return LlmReply(failure="invalid_output", usage=usage)
        text = "".join(b.text for b in message.content if b.type == "text")
        return parsed(output_model, text, usage)
