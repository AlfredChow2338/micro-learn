from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse
from uuid import uuid4

import psycopg
import pytest
from app.config import Settings
from psycopg.rows import dict_row


def configured_postgres_url() -> str | None:
    for key in ("TEST_POSTGRES_URL", "DATABASE_URL"):
        value = (os.environ.get(key) or "").strip()
        if value:
            return value
    return None


def require_postgres_url() -> str:
    url = configured_postgres_url()
    if not url:
        pytest.skip("Set TEST_POSTGRES_URL or DATABASE_URL to run real Postgres E2E tests")
    return url


def _with_database(url: str, database: str) -> str:
    parsed = urlparse(url)
    return urlunparse(parsed._replace(path=f"/{database}"))


def admin_url(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path.lstrip("/") or "postgres"
    if path in {"", "postgres"}:
        return _with_database(url, "postgres")
    return _with_database(url, "postgres")


def connect(url: str) -> psycopg.Connection[dict[str, Any]]:
    return psycopg.connect(url, row_factory=dict_row, autocommit=True)


@pytest.fixture
def postgres_url() -> Iterator[str]:
    base = require_postgres_url()
    db_name = f"ml_e2e_{uuid4().hex[:12]}"
    admin = admin_url(base)
    with connect(admin) as conn:
        conn.execute(f'CREATE DATABASE "{db_name}"')
    created = _with_database(base, db_name)
    try:
        yield created
    finally:
        with connect(admin) as conn:
            conn.execute(
                """
                SELECT pg_terminate_backend(pid)
                FROM pg_stat_activity
                WHERE datname = %s AND pid <> pg_backend_pid()
                """,
                (db_name,),
            )
            conn.execute(f'DROP DATABASE IF EXISTS "{db_name}"')


@pytest.fixture
def postgres_settings(tmp_path: Path, postgres_url: str) -> Settings:
    return Settings(
        microlearn_data_dir=tmp_path / "data",
        llm_api_key=None,
        trace_log_path=tmp_path / "traces" / "generation_traces.jsonl",
        auth_jwt_secret="test-auth-jwt-secret-32bytes-min",
        database_url=postgres_url,
    )


def fetch_all(url: str, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with connect(url) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def fetch_one(url: str, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    rows = fetch_all(url, sql, params)
    return rows[0] if rows else None
