"""화면 테스트의 가짜 백엔드를 준비한다."""

import pytest

from frontend import api
from frontend.tests.samples import Backend


@pytest.fixture
def backend(monkeypatch: pytest.MonkeyPatch) -> Backend:
    """api 호출을 가짜로 바꾼다."""
    fake = Backend()
    monkeypatch.setattr(api, "extract", fake.extract)
    monkeypatch.setattr(api, "review", fake.review)
    monkeypatch.setattr(api, "analyze", fake.analyze)
    return fake
