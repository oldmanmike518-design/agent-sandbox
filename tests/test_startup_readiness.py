from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from app.core.config import settings
from app.main import app
from app.services.readiness import expected_schema_revision, wait_until_ready

ROOT = Path(__file__).resolve().parents[1]


class _Result:
    def __init__(self, revision: str | None) -> None:
        self.revision = revision

    def scalar_one_or_none(self) -> str | None:
        return self.revision


class _Session:
    def __init__(self, outcome: object) -> None:
        self.outcome = outcome

    async def __aenter__(self) -> "_Session":
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def execute(self, _query: object) -> _Result:
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return _Result(self.outcome)  # type: ignore[arg-type]


def _factory(outcomes: list[object]):
    calls: list[int] = []

    def factory() -> _Session:
        calls.append(1)
        return _Session(outcomes[min(len(calls), len(outcomes)) - 1])

    return factory, calls


def test_startup_waits_for_a_waking_database() -> None:
    factory, calls = _factory(
        [OSError("waking"), OSError("waking"), expected_schema_revision()]
    )

    result = asyncio.run(wait_until_ready(factory, 5, interval_seconds=0))

    assert result.ready is True
    assert len(calls) == 3


def test_startup_fails_fast_on_schema_mismatch() -> None:
    factory, calls = _factory(["old-revision"])

    with pytest.raises(RuntimeError, match="schema does not match"):
        asyncio.run(wait_until_ready(factory, 5, interval_seconds=0))
    assert len(calls) == 1


def test_startup_gives_up_when_database_stays_unavailable() -> None:
    factory, _calls = _factory([OSError("down")])

    with pytest.raises(RuntimeError, match="database unavailable"):
        asyncio.run(wait_until_ready(factory, 0, interval_seconds=0))


def test_lifespan_aborts_startup_when_not_ready(monkeypatch) -> None:
    factory, _calls = _factory(["old-revision"])
    monkeypatch.setattr(settings, "STARTUP_READINESS_TIMEOUT_SECONDS", 1)
    monkeypatch.setattr("app.main.AsyncSessionLocal", factory)

    async def start() -> None:
        async with app.router.lifespan_context(app):
            pass

    with pytest.raises(RuntimeError):
        asyncio.run(start())


def test_lifespan_skips_check_when_disabled(monkeypatch) -> None:
    def factory() -> _Session:
        raise AssertionError("no database access expected")

    monkeypatch.setattr(settings, "STARTUP_READINESS_TIMEOUT_SECONDS", 0)
    monkeypatch.setattr("app.main.AsyncSessionLocal", factory)

    async def start() -> None:
        async with app.router.lifespan_context(app):
            pass

    asyncio.run(start())


def test_healthz_never_touches_the_database(monkeypatch) -> None:
    from httpx import ASGITransport, AsyncClient

    from app.db.session import get_session

    async def forbidden():
        raise AssertionError("/healthz must not open a database session")
        yield  # pragma: no cover

    app.dependency_overrides[get_session] = forbidden
    monkeypatch.setattr(
        "app.main.check_readiness",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no readiness")),
    )

    async def call():
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.get("/healthz")

    try:
        response = asyncio.run(call())
    finally:
        app.dependency_overrides.pop(get_session, None)
    assert response.status_code == 200


def test_platform_health_checks_use_liveness_and_startup_gate_fits_timeout() -> None:
    railway = json.loads((ROOT / "railway.json").read_text())["deploy"]
    dockerfile = (ROOT / "Dockerfile").read_text()
    serve = (ROOT / "scripts" / "serve.sh").read_text()

    assert railway["healthcheckPath"] == "/healthz"
    assert "/healthz" in dockerfile and "/readyz" not in dockerfile
    assert 'STARTUP_READINESS_TIMEOUT_SECONDS:-90' in serve
    assert 90 < railway["healthcheckTimeout"]


def test_timeout_covers_stalled_database_query() -> None:
    class Stalled(_Session):
        async def execute(self, _query: object) -> _Result:
            await asyncio.sleep(1)
            return _Result(expected_schema_revision())

    with pytest.raises(RuntimeError, match="database unavailable"):
        asyncio.run(wait_until_ready(lambda: Stalled(None), 0.02))
