"""Integration tests need a real PostgreSQL, and never the development one.

- scripts/check (and CI) start the throwaway database themselves and pass TEST_DATABASE_URL.
- Run any other way (the IDE's run button, plain `uv run pytest`), the session starts its own
  throwaway database (compose project pybase-ide) and removes it (down -v) when the session ends.
  DATABASE_URL is ignored, so a development setting can never reach these tests.

Isolation: every test leaves the tables empty (TRUNCATE after each test).
"""

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.pool import NullPool

from app.main import create_app
from app.models import Base
from tests.dbsupport import (
    BACKEND_DIR,
    resolve_test_database,
    start_ide_database,
    stop_ide_database,
)
from tests.support import SITE_KEY, FakeIdentity, MemoryStorage, override


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    previous = os.environ.get("DATABASE_URL")
    url, start_own = resolve_test_database(os.environ)
    if start_own:
        start_ide_database()
    os.environ["DATABASE_URL"] = url
    try:
        command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
        yield url
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        if start_own:
            stop_ide_database()


@pytest.fixture(scope="session")
def engine(database_url: str) -> Iterator[Engine]:
    db_engine = create_engine(database_url, poolclass=NullPool)
    yield db_engine
    db_engine.dispose()


@pytest.fixture(autouse=True)
def _empty_tables(engine: Engine) -> Iterator[None]:
    yield
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@dataclass
class Api:
    client: TestClient
    storage: MemoryStorage

    def headers_for(self, role: str | None = None, email: str | None = None) -> dict[str, str]:
        """Bearer headers of a signed-in user (created with `role` first when given)."""
        if role is None:
            response = self.client.post("/api/v1/auth/dev-login", json={})
        else:
            email = email or f"{role}@example.com"
            superadmin = self.headers_for()
            created = self.client.post(
                "/api/v1/users", json={"email": email, "role": role}, headers=superadmin
            )
            assert created.status_code == 201, created.text
            response = self.client.post("/api/v1/auth/google", json={"id_token": f"google:{email}"})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    @property
    def site(self) -> dict[str, str]:
        return {"X-Api-Key": SITE_KEY}


@pytest.fixture
def api(database_url: str) -> Iterator[Api]:
    storage = MemoryStorage()
    app = create_app(storage=storage)
    override(app, identity=FakeIdentity())
    with TestClient(app, raise_server_exceptions=False) as client:
        yield Api(client, storage)


@pytest.fixture
def upload(api: Api) -> Callable[..., str]:
    def _upload(kind: str, data: bytes, name: str, headers: dict[str, str]) -> str:
        response = api.client.post(
            "/api/v1/files", data={"kind": kind}, files={"file": (name, data)}, headers=headers
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    return _upload
