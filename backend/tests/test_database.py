from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from app.config import Settings
from app.database import SCHEMA, Database
from app.db import (
    adapt_sql,
    dialect_for_url,
    is_postgres_url,
    normalize_database_url,
    postgres_connect_kwargs,
    split_sql_script,
)


def test_sqlite_fallback_when_database_url_unset(settings: Settings) -> None:
    assert dialect_for_url(settings.database_url) == "sqlite"
    db = Database(settings)
    assert db.dialect == "sqlite"
    assert db.path == settings.db_path
    user = db.create_guest_user()
    assert user.provider == "guest"


def test_postgres_url_detection() -> None:
    assert is_postgres_url("postgresql://db.example/microlearn")
    assert is_postgres_url("postgres://db.example/microlearn")
    assert is_postgres_url("postgresql+psycopg://db.example/microlearn")
    assert not is_postgres_url(None)
    assert not is_postgres_url("")
    assert not is_postgres_url("sqlite:///tmp/microlearn.db")
    assert dialect_for_url("postgresql://localhost/microlearn") == "postgres"


def test_normalize_database_url_converts_scheme_and_requires_ssl() -> None:
    normalized = normalize_database_url(
        "postgres://postgres.abcd:secret@aws-0-us-east-1.pooler.supabase.com:6543/postgres"
    )
    parsed = urlparse(normalized)
    assert parsed.scheme == "postgresql"
    assert parsed.hostname == "aws-0-us-east-1.pooler.supabase.com"
    assert parsed.port == 6543
    assert parse_qs(parsed.query)["sslmode"] == ["require"]

    session_pooler = normalize_database_url(
        "postgresql://postgres.abcd:secret@aws-0-us-east-1.pooler.supabase.com:5432/postgres"
    )
    assert parse_qs(urlparse(session_pooler).query)["sslmode"] == ["require"]


def test_normalize_database_url_keeps_explicit_sslmode_and_localhost() -> None:
    explicit = normalize_database_url(
        "postgresql://postgres:secret@db.example.com:5432/postgres?sslmode=verify-full"
    )
    assert parse_qs(urlparse(explicit).query)["sslmode"] == ["verify-full"]

    local = normalize_database_url("postgresql://postgres:secret@localhost:5432/microlearn")
    assert "sslmode" not in parse_qs(urlparse(local).query)

    loopback = normalize_database_url("postgresql://postgres:secret@127.0.0.1:5432/microlearn")
    assert "sslmode" not in parse_qs(urlparse(loopback).query)


def test_normalize_database_url_rejects_non_postgres() -> None:
    with pytest.raises(ValueError, match="PostgreSQL"):
        normalize_database_url("sqlite:///tmp/microlearn.db")


def test_postgres_connect_kwargs_disable_prepared_statements() -> None:
    kwargs = postgres_connect_kwargs()
    assert kwargs["prepare_threshold"] is None
    assert kwargs["autocommit"] is False


def test_adapt_sql_uses_postgres_placeholders() -> None:
    sql = "SELECT * FROM users WHERE provider = ? AND provider_sub = ?"
    assert adapt_sql(sql, "sqlite") == sql
    assert adapt_sql(sql, "postgres") == "SELECT * FROM users WHERE provider = %s AND provider_sub = %s"


def test_schema_statements_are_portable() -> None:
    statements = split_sql_script(SCHEMA)
    assert statements
    joined = "\n".join(statements).upper()
    for table in ("USERS", "DECKS", "CARDS", "SESSIONS", "SESSION_ANSWERS", "WEAKNESSES", "EVENTS"):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in joined
    assert "AUTOINCREMENT" not in joined
    assert "WITHOUT ROWID" not in joined
    portable = adapt_sql(
        "UPDATE cards SET priority = CASE WHEN priority - 20 < 0 THEN 0 ELSE priority - 20 END WHERE id = ?",
        "postgres",
    )
    assert "%s" in portable
    assert "MAX(0," not in portable


def test_database_connects_to_postgres_with_pooler_safe_kwargs(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, Any] = {}

    class FakeCursor:
        def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> FakeCursor:
            captured.setdefault("statements", []).append((sql, params))
            return self

        def fetchone(self) -> None:
            return None

        def fetchall(self) -> list[Any]:
            return []

    class FakeConnection:
        def cursor(self) -> FakeCursor:
            return FakeCursor()

        def commit(self) -> None:
            captured["committed"] = True

        def rollback(self) -> None:
            captured["rolled_back"] = True

        def close(self) -> None:
            captured["closed"] = True

    def fake_connect(url: str, **kwargs: Any) -> FakeConnection:
        captured["url"] = url
        captured["kwargs"] = kwargs
        return FakeConnection()

    monkeypatch.setattr("psycopg.connect", fake_connect)
    configured = settings.model_copy(
        update={
            "database_url": (
                "postgres://postgres.abcd:secret@aws-0-us-east-1.pooler.supabase.com:6543/postgres"
            )
        }
    )
    db = Database(configured)
    assert db.dialect == "postgres"
    parsed = urlparse(str(captured["url"]))
    assert parsed.scheme == "postgresql"
    assert parse_qs(parsed.query)["sslmode"] == ["require"]
    assert captured["kwargs"]["prepare_threshold"] is None
    statements = [sql for sql, _params in captured["statements"]]
    assert any("CREATE TABLE IF NOT EXISTS users" in sql for sql in statements)
    assert any("%s" in sql for sql in statements)
