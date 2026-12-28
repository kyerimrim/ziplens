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


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LAW_TOP_K", 1),
        ("LAW_TOP_K", 20),
        ("LAW_MIN_SIMILARITY", -1),
        ("LAW_MIN_SIMILARITY", 1),
    ],
)
def test_law01_ac12_law_settings_accept_bounds(name: str, value: float) -> None:
    """법령 검색 설정의 경계값은 받는다."""
    # when
    settings = Settings(
        _env_file=None, HMAC_SECRET_KEY="0f" * 32, **DB, **{name: value}
    )

    # then
    assert getattr(settings, name) == value


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LAW_TOP_K", 0),
        ("LAW_TOP_K", 21),
        ("LAW_MIN_SIMILARITY", 1.1),
        ("LAW_MIN_SIMILARITY", -1.1),
    ],
)
def test_law01_ac12_law_settings_out_of_range_fail(name: str, value: float) -> None:
    """범위 밖의 법령 검색 설정은 불러오지 못한다."""
    # when / then
    with pytest.raises(ValidationError):
        Settings(_env_file=None, HMAC_SECRET_KEY="0f" * 32, **DB, **{name: value})


TERM_BOUNDS = {
    "TERM_LLM_MAX_TERMS": (1, 500),
    "TERM_LLM_MAX_CHARS": (1, 2000),
    "TERM_LLM_CONCURRENCY": (1, 16),
    "LLM_TIMEOUT_SECONDS": (1, 180),
    "TERM_CHECK_TIMEOUT_SECONDS": (1, 480),
}


@pytest.mark.parametrize(("name", "bounds"), TERM_BOUNDS.items())
def test_anl04_ac9_term_settings_bounds(name: str, bounds: tuple[int, int]) -> None:
    """특약 점검 설정은 경계값을 받고 바로 밖의 값은 불러오지 못한다."""
    # given
    base = {"_env_file": None, "HMAC_SECRET_KEY": "0f" * 32, **DB}

    # when / then
    for value in bounds:
        assert getattr(Settings(**base, **{name: value}), name) == value
    for value in (bounds[0] - 1, bounds[1] + 1):
        with pytest.raises(ValidationError):
            Settings(**base, **{name: value})
