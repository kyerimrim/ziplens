import re
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    POSTGRES_HOST: str = "127.0.0.1"
    POSTGRES_DB: str
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_PORT: int
    HMAC_SECRET_KEY: SecretStr
    LAW_TOP_K: int = Field(default=5, ge=1, le=20)
    # 설정용 질문으로 정한 값(docs/eval/LAW-01.md). 모델을 바꾸면 다시 정한다.
    LAW_MIN_SIMILARITY: float = Field(default=0.4517, ge=-1, le=1)
    LAW_API_OC: SecretStr | None = None
    LLM_PROVIDER: Literal["claude", "groq"] = "claude"
    ANTHROPIC_API_KEY: SecretStr | None = None
    GROQ_API_KEY: SecretStr | None = None
    TERM_LLM_MAX_TERMS: int = Field(default=30, ge=1, le=500)
    TERM_LLM_MAX_CHARS: int = Field(default=2000, ge=1, le=2000)
    TERM_LLM_CONCURRENCY: int = Field(default=4, ge=1, le=16)
    LLM_TIMEOUT_SECONDS: float = Field(default=30, ge=1, le=180)
    TERM_CHECK_TIMEOUT_SECONDS: float = Field(default=180, ge=1, le=480)

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore",
        hide_input_in_errors=True,
    )

    @field_validator("HMAC_SECRET_KEY")
    @classmethod
    def check_secret(cls, value: SecretStr) -> SecretStr:
        """32바이트 이상의 16진수만 받는다. 오류에 값은 넣지 않는다."""
        if not re.fullmatch(r"(?:[0-9a-fA-F]{2}){32,}", value.get_secret_value()):
            raise ValueError("HMAC_SECRET_KEY는 32바이트 이상의 16진수여야 합니다.")
        return value


settings = Settings()
