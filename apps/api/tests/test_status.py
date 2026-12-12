from contextlib import contextmanager

import httpx
import pytest
from sqlalchemy.exc import OperationalError

from apps.api.app.main import app, lifespan

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


class Database:
    def __init__(self, available):
        self.available = available

    @contextmanager
    def connect(self):
        if not self.available:
            raise OperationalError(None, None, RuntimeError("private DB details"))
        yield self

    def execute(self, statement):
        assert str(statement) == "SELECT 1"

    def dispose(self):
        pass


async def test_health_and_database_readiness(monkeypatch):
    monkeypatch.setenv(
        "UNICARE_DATABASE_URL", "postgresql+psycopg://fixture@localhost/fixture"
    )
    database = Database(available=True)
    monkeypatch.setattr("apps.api.app.main.create_engine", lambda *args, **kwargs: database)
    async with lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for available, code, status in [
            (True, 200, "ready"), (False, 503, "unavailable")
        ]:
            database.available = available
            assert (await client.get("/healthz")).json() == {"status": "ok"}
            response = await client.get("/readyz")
            assert response.status_code == code
            assert response.json() == {"status": status}


async def test_invalid_database_config_keeps_liveness(monkeypatch):
    monkeypatch.setenv("UNICARE_DATABASE_URL", "sqlite://")
    async with lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/healthz")).status_code == 200
        assert (await client.get("/readyz")).status_code == 503
