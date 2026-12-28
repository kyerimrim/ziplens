import pytest
from pydantic import ValidationError

from backend.core.config import Settings

DB = {
    "POSTGRES_DB": "db",
    "POSTGRES_USER": "user",
    "POSTGRES_PASSWORD": "pw",
    "POSTGRES_PORT": 5432,
}


@pytest.mark.parametrize("key", [None, "ab" * 31, "zz" * 32])
def test_doc03_ac34_bad_key_fails_without_value(
    monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    """키가 없거나 짧거나 16진수가 아니면 실패하고 값은 알리지 않는다."""
    # given
    monkeypatch.delenv("HMAC_SECRET_KEY", raising=False)
    extra = {} if key is None else {"HMAC_SECRET_KEY": key}

    # when
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, **DB, **extra)

    # then
    assert "HMAC_SECRET_KEY" in str(error.value)
    assert key is None or key not in str(error.value)


def test_doc03_ac34_32_bytes_key_loads() -> None:
    """32바이트 키는 받는다."""
    # when
    settings = Settings(_env_file=None, HMAC_SECRET_KEY="0f" * 32, **DB)

    # then
    assert settings.HMAC_SECRET_KEY.get_secret_value() == "0f" * 32
