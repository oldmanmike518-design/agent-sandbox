from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReadinessResult:
    ready: bool
    database: str
    schema: str


@lru_cache(maxsize=1)
def expected_schema_revision() -> str:
    project_root = Path(__file__).resolve().parents[2]
    config = Config()
    config.set_main_option("script_location", str(project_root / "alembic"))
    revision = ScriptDirectory.from_config(config).get_current_head()
    if revision is None:
        raise RuntimeError("Alembic has no head revision")
    return revision


async def check_readiness(session: AsyncSession) -> ReadinessResult:
    result = await session.execute(text("SELECT version_num FROM alembic_version"))
    current_revision = result.scalar_one_or_none()
    schema = "current" if current_revision == expected_schema_revision() else "mismatch"
    return ReadinessResult(
        ready=schema == "current",
        database="available",
        schema=schema,
    )


async def wait_until_ready(
    session_factory: Callable[[], AsyncSession],
    timeout_seconds: float,
    *,
    interval_seconds: float = 2.0,
) -> ReadinessResult:
    """Check the database and schema once at process start.

    Retries while the database is unreachable (a scaled-to-zero Neon compute
    wakes on the first connection), up to ``timeout_seconds``. A schema
    mismatch is final: migrations run before the process starts, so retrying
    cannot fix it. Raises RuntimeError when the process must not serve.
    """
    attempt = 0
    try:
        async with asyncio.timeout(timeout_seconds):
            while True:
                attempt += 1
                try:
                    async with session_factory() as session:
                        result = await check_readiness(session)
                except Exception as exc:
                    logger.warning(
                        "Startup readiness attempt %d failed (%s)",
                        attempt,
                        type(exc).__name__,
                    )
                    await asyncio.sleep(interval_seconds)
                    continue
                if not result.ready:
                    raise RuntimeError(
                        "database schema does not match this release "
                        f"(expected {expected_schema_revision()})"
                    )
                logger.info("Startup readiness passed after %d attempt(s)", attempt)
                return result
    except TimeoutError:
        raise RuntimeError(
            f"database unavailable after {attempt} startup readiness attempts"
        ) from None
