"""Phase 5 tests: deploy config, Postgres/Neon dialect compatibility, and Render manifest checks."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from alembic import command
from alembic.config import Config
from sqlalchemy import update
from sqlalchemy.dialects import postgresql

from app.config import Settings, normalize_database_url
from app.db.models import Confirmation
from app.db.session import create_async_db_engine
from app.mcp_server.server import _effective_allowed_hosts, _effective_allowed_origins

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "postgres://user:pass@ep-cool-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
            "postgresql+psycopg://user:pass@ep-cool-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
        ),
        (
            "postgresql://user:pass@ep-cool.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
            "postgresql+psycopg://user:pass@ep-cool.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
        ),
        (
            "postgresql+psycopg://user:pass@host/db?sslmode=require",
            "postgresql+psycopg://user:pass@host/db?sslmode=require",
        ),
    ],
)
def test_neon_postgres_url_normalization(raw: str, expected: str) -> None:
    assert normalize_database_url(raw) == expected


def test_postgres_engine_disables_prepared_statements_and_recycles() -> None:
    engine = create_async_db_engine(
        "postgresql://user:pass@ep-test-pooler.neon.tech/twiggy?sslmode=require"
    )
    try:
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.pool._recycle == 300  # noqa: SLF001
    finally:
        engine.sync_engine.dispose()


def test_atomic_confirmation_update_compiles_for_postgres() -> None:
    now = datetime(2026, 12, 22, 14, 30, tzinfo=UTC)
    stmt = (
        update(Confirmation)
        .where(
            Confirmation.id == "conf_abc",
            Confirmation.user_id == "user_1",
            Confirmation.used_at.is_(None),
            Confirmation.expires_at > now,
            Confirmation.cart_id == "cart_1",
            Confirmation.cart_version == 2,
            Confirmation.total == 500,
        )
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    compiled = str(stmt.compile(dialect=postgresql.dialect()))
    assert "UPDATE confirmations SET used_at=" in compiled
    assert "used_at IS NULL" in compiled
    assert "expires_at >" in compiled
    assert "cart_version =" in compiled
    assert "total =" in compiled


def test_alembic_offline_ddl_for_postgres(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        "DIRECT_DATABASE_URL",
        "postgresql://user:pass@ep-direct.neon.tech/twiggy?sslmode=require",
    )
    monkeypatch.delenv("DATABASE_URL", raising=False)
    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "app" / "db" / "migrations"))
    command.upgrade(cfg, "head", sql=True)
    ddl = capsys.readouterr().out
    assert "CREATE TABLE restaurants" in ddl
    assert "CREATE TABLE dishes" in ddl
    assert "CREATE TABLE confirmations" in ddl
    assert "CREATE TABLE orders" in ddl
    assert "TIMESTAMP WITH TIME ZONE" in ddl


def test_dockerfile_start_script_and_render_yaml() -> None:
    dockerfile = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.13-slim" in dockerfile
    assert "USER appuser" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "/health" in dockerfile
    assert "scripts/start.sh" in dockerfile

    start_bytes = (PROJECT_ROOT / "scripts" / "start.sh").read_bytes()
    assert b"\r\n" not in start_bytes, "start.sh must use LF line endings for Linux containers"
    start_sh = start_bytes.decode("utf-8")
    assert "alembic upgrade head" in start_sh
    assert "scripts.seed" in start_sh
    assert "--host 0.0.0.0" in start_sh
    assert "${PORT:-8000}" in start_sh
    assert "--workers 1" in start_sh

    manifest = yaml.safe_load((PROJECT_ROOT / "render.yaml").read_text(encoding="utf-8"))
    svc = manifest["services"][0]
    assert svc["plan"] == "free"
    assert svc["runtime"] == "docker"
    assert svc["healthCheckPath"] == "/health"
    env_keys = {entry["key"] for entry in svc["envVars"]}
    assert {"DATABASE_URL", "DIRECT_DATABASE_URL", "PUBLIC_URL", "SESSION_SECRET"} <= env_keys
    assert "TWIGGY_NOW" not in env_keys


def test_mcp_allowed_hosts_and_origins_auto_include_public_url() -> None:
    cfg = Settings(
        _env_file=None,
        public_url="https://twiggy-genie.onrender.com",
        allowed_hosts="127.0.0.1:*,localhost:*",
        allowed_origins="http://127.0.0.1:*,http://localhost:*",
    )
    hosts = _effective_allowed_hosts(cfg)
    origins = _effective_allowed_origins(cfg)
    assert "twiggy-genie.onrender.com" in hosts
    assert "https://twiggy-genie.onrender.com" in origins


def test_vercel_mcp_url_and_config(monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    from pathlib import Path

    from app.genie.agent import GenieAgent

    vercel_cfg = json.loads(
        (Path(__file__).resolve().parent.parent / "vercel.json").read_text(encoding="utf-8")
    )
    assert "app/main.py" in vercel_cfg["functions"]
    assert vercel_cfg["functions"]["app/main.py"]["maxDuration"] == 300

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "twiggy-genie.vercel.app")
    agent = GenieAgent(settings=Settings(_env_file=None, public_url="http://127.0.0.1:8000"))
    assert agent._resolve_mcp_url() == "https://twiggy-genie.vercel.app/mcp"  # noqa: SLF001

    agent_pub = GenieAgent(
        settings=Settings(_env_file=None, public_url="https://custom.twiggy.app")
    )
    assert agent_pub._resolve_mcp_url() == "https://custom.twiggy.app/mcp"  # noqa: SLF001
