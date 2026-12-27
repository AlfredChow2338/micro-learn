from __future__ import annotations

from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

Dialect = Literal["sqlite", "postgres"]

LOCAL_POSTGRES_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "[::1]"})
POSTGRES_SCHEMES = frozenset(
    {
        "postgres",
        "postgresql",
        "postgresql+psycopg",
        "postgresql+psycopg2",
    }
)


def configured_database_url(raw: str | None) -> str | None:
    value = (raw or "").strip()
    return value or None


def is_postgres_url(raw: str | None) -> bool:
    value = configured_database_url(raw)
    if value is None:
        return False
    scheme = urlparse(value).scheme.lower()
    return scheme in POSTGRES_SCHEMES


def dialect_for_url(raw: str | None) -> Dialect:
    return "postgres" if is_postgres_url(raw) else "sqlite"


def _is_local_postgres_host(hostname: str | None) -> bool:
    if hostname is None or hostname == "":
        return True
    return hostname.lower() in LOCAL_POSTGRES_HOSTS


def normalize_database_url(raw: str) -> str:
    """Normalize Postgres URLs for psycopg and Supabase poolers.

    Converts ``postgres://`` and SQLAlchemy-style schemes to ``postgresql://``.
    Adds ``sslmode=require`` for non-localhost hosts unless the URL already sets
    ``sslmode``. Local connections stay unchanged so pytest and local Postgres
    remain easy to use.
    """
    value = raw.strip()
    parsed = urlparse(value)
    scheme = parsed.scheme.lower()
    if scheme not in POSTGRES_SCHEMES:
        raise ValueError("DATABASE_URL must be a PostgreSQL URL")
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    query_keys = {key.lower() for key, _ in query_pairs}
    if "sslmode" not in query_keys and not _is_local_postgres_host(parsed.hostname):
        query_pairs.append(("sslmode", "require"))
    return urlunparse(
        (
            "postgresql",
            parsed.netloc,
            parsed.path,
            parsed.params,
            urlencode(query_pairs),
            parsed.fragment,
        )
    )


def postgres_connect_kwargs() -> dict[str, Any]:
    # prepare_threshold=None disables automatic prepared statements, which
    # PgBouncer/Supabase Transaction Pooler (port 6543) cannot support.
    return {
        "prepare_threshold": None,
        "autocommit": False,
    }


def adapt_sql(sql: str, dialect: Dialect) -> str:
    if dialect == "sqlite":
        return sql
    return sql.replace("?", "%s")


def split_sql_script(script: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    for raw_line in script.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("--"):
            continue
        current.append(raw_line)
        if line.endswith(";"):
            statement = "\n".join(current).strip().rstrip(";").strip()
            if statement:
                statements.append(statement)
            current = []
    tail = "\n".join(current).strip().rstrip(";").strip()
    if tail:
        statements.append(tail)
    return statements
