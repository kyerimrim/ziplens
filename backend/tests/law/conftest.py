"""실제 DB 테스트가 쓰는 임시 데이터베이스."""

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine

from backend.core.session import database_url
from backend.law import loader, service, snapshot
from backend.tests.law import fakes

INI = Path(__file__).resolve().parents[2] / "alembic.ini"


@pytest.fixture
def law_engine() -> Iterator[Engine]:
    """이름이 임의인 데이터베이스를 만들어 마이그레이션하고, 끝나면 그것만 지운다."""
    name = f"ziplens_test_{uuid.uuid4().hex}"
    admin = create_engine(database_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.exec_driver_sql(f'CREATE DATABASE "{name}"')
    url = database_url.set(database=name)
    engine = create_engine(url)
    try:
        config = Config(str(INI))
        config.attributes["url"] = url
        command.upgrade(config, "head")
        yield engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')
        admin.dispose()


@pytest.fixture
def law_repository(monkeypatch: pytest.MonkeyPatch) -> fakes.FakeRepository:
    """커밋된 수집본을 가짜 모델로 적재한 저장소를 조회에 쓰게 한다."""
    repository = fakes.FakeRepository()
    loader.load(snapshot.read(), fakes.FakeModel(), repository)
    monkeypatch.setattr(service, "LawRepository", lambda: repository)
    return repository
