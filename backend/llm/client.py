"""LLM 제공자에 공통인 인터페이스. 입력과 출력은 저장하거나 남기지 않는다."""

import asyncio
from collections.abc import Coroutine
from typing import Any, Literal, NamedTuple, Protocol

from pydantic import BaseModel, ValidationError

MAX_OUTPUT_TOKENS = 8000


class Usage(NamedTuple):
    input_tokens: int = 0
    output_tokens: int = 0


class LlmReply(NamedTuple):
    """호출 한 번의 결과. 원래 예외와 본문은 담지 않는다."""

    output: BaseModel | None = None
    failure: Literal["retryable", "rejected", "invalid_output"] | None = None
    rate_limited: bool = False
    retry_after: float | None = None
    usage: Usage = Usage()


class LLMClient(Protocol):
    """HTTP 요청을 1회만 보낸다. 재시도는 호출하는 쪽이 한다."""

    def complete(
        self,
        instructions: str,
        content: str,
        output_model: type[BaseModel],
        timeout: float,
    ) -> LlmReply: ...


def strict_schema(model: type[BaseModel]) -> dict:
    """두 제공자의 strict 조건대로 모든 객체에서 다른 속성을 막는다."""

    def close(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object":
                node["additionalProperties"] = False
            for child in node.values():
                close(child)
        elif isinstance(node, list):
            for child in node:
                close(child)

    schema = model.model_json_schema()
    close(schema)
    return schema


def parsed(model: type[BaseModel], text: str, usage: Usage) -> LlmReply:
    """출력을 검증한다. 검증 오류에는 출력이 담길 수 있어 버린다."""
    try:
        return LlmReply(output=model.model_validate_json(text), usage=usage)
    except ValidationError:
        return LlmReply(failure="invalid_output", usage=usage)


def retry_after(value: str | None) -> float:
    try:
        return max(float(value), 0.0) if value else 1.0
    except ValueError:
        return 1.0


def run_within[T](work: Coroutine[Any, Any, T], timeout: float) -> T:
    """연결·읽기 단계별이 아니라 호출 전체의 시간을 제한한다."""
    return asyncio.run(asyncio.wait_for(work, timeout))
