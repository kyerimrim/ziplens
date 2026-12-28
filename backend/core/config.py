import re
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    POSTGRES_HOST: str = "127.0.0.1"
    POSTGRES_DB: str
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_PORT: int
    HMAC_SECRET_KEY: SecretStr
    LAW_API_OC: SecretStr | None = None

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
