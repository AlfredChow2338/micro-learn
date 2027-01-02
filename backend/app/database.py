from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.auth import OAuthSignInResult, User
from app.config import Settings
from app.db import (
    Dialect,
    adapt_sql,
    configured_database_url,
    dialect_for_url,
    normalize_database_url,
    postgres_connect_kwargs,
    split_sql_script,
)
from app.spaced import (
    ReviewUpdate,
    apply_review,
    downgrade_correct_to_guess,
    interval_for_streak,
    is_due,
    isoformat_utc,
    parse_utc,
    review_state_from_row,
)

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    provider_sub TEXT NOT NULL,
    email TEXT,
    display_name TEXT,
    created_at TEXT NOT NULL,
    last_login_at TEXT NOT NULL,
    UNIQUE (provider, provider_sub)
);

CREATE TABLE IF NOT EXISTS decks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    source_filename TEXT NOT NULL,
    source_type TEXT NOT NULL,
    status TEXT NOT NULL,
    error_message TEXT,
    stored_path TEXT,
    extracted_text TEXT,
    created_at TEXT NOT NULL,
    user_id TEXT,
    is_starter INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS cards (
    id TEXT PRIMARY KEY,
    deck_id TEXT NOT NULL,
    card_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    topic TEXT NOT NULL DEFAULT 'General',
    priority INTEGER NOT NULL DEFAULT 50,
    due INTEGER NOT NULL DEFAULT 1,
    times_seen INTEGER NOT NULL DEFAULT 0,
    times_correct INTEGER NOT NULL DEFAULT 0,
    last_seen_at TEXT,
    stability_days REAL NOT NULL DEFAULT 1.0,
    interval_days INTEGER NOT NULL DEFAULT 0,
    next_review_at TEXT,
    last_reviewed_at TEXT,
    consecutive_correct INTEGER NOT NULL DEFAULT 0,
    last_correct_session_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    correct_count INTEGER NOT NULL DEFAULT 0,
    miss_count INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (deck_id) REFERENCES decks(id)
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    deck_id TEXT,
    deck_title TEXT NOT NULL,
    card_ids_json TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    elapsed_seconds REAL,
    retry_of_session_id TEXT,
    user_id TEXT,
    status TEXT NOT NULL DEFAULT 'in_progress',
    updated_at TEXT,
    mode TEXT NOT NULL DEFAULT 'deck',
    client_session_id TEXT
);

CREATE TABLE IF NOT EXISTS session_answers (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    card_id TEXT NOT NULL,
    is_correct INTEGER NOT NULL,
    answer_json TEXT NOT NULL,
    explanation TEXT NOT NULL,
    correct_answer TEXT NOT NULL,
    answered_at TEXT NOT NULL,
    guessed INTEGER NOT NULL DEFAULT 0,
    UNIQUE (session_id, card_id),
    FOREIGN KEY (session_id) REFERENCES sessions(id),
    FOREIGN KEY (card_id) REFERENCES cards(id)
);

CREATE TABLE IF NOT EXISTS weaknesses (
    card_id TEXT PRIMARY KEY,
    deck_id TEXT NOT NULL,
    miss_count INTEGER NOT NULL DEFAULT 0,
    last_wrong_answer TEXT,
    last_missed_at TEXT,
    resolved INTEGER NOT NULL DEFAULT 0,
    resolved_at TEXT,
    user_id TEXT,
    stability_days REAL NOT NULL DEFAULT 1.0,
    interval_days INTEGER NOT NULL DEFAULT 0,
    next_review_at TEXT,
    last_reviewed_at TEXT,
    consecutive_correct INTEGER NOT NULL DEFAULT 0,
    last_correct_session_id TEXT,
    FOREIGN KEY (card_id) REFERENCES cards(id),
    FOREIGN KEY (deck_id) REFERENCES decks(id)
);

CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    user_id TEXT NOT NULL,
    event_name TEXT NOT NULL,
    session_id TEXT,
    properties_json TEXT NOT NULL,
    client_ts TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_preferences (
    user_id TEXT PRIMARY KEY,
    daily_goal_rounds INTEGER NOT NULL DEFAULT 1,
    reminder_enabled INTEGER NOT NULL DEFAULT 0,
    reminder_hour INTEGER NOT NULL DEFAULT 8,
    reminder_minute INTEGER NOT NULL DEFAULT 30,
    timezone TEXT NOT NULL DEFAULT 'UTC',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE INDEX IF NOT EXISTS idx_cards_deck ON cards(deck_id);
CREATE INDEX IF NOT EXISTS idx_cards_due ON cards(due, priority);
CREATE INDEX IF NOT EXISTS idx_answers_session ON session_answers(session_id);
CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_sessions_user_completed ON sessions(user_id, completed_at);
"""

DECK_SELECT = """
SELECT
    d.*,
    (SELECT COUNT(*) FROM cards c WHERE c.deck_id = d.id) AS card_count
FROM decks d
"""


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime | None = None) -> str:
    return (dt or utcnow()).isoformat()


def new_id() -> str:
    return str(uuid4())


class CompatCursor:
    def __init__(self, raw: Any, dialect: Dialect) -> None:
        self._raw = raw
        self._dialect = dialect

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> CompatCursor:
        self._raw.execute(adapt_sql(sql, self._dialect), params)
        return self

    def fetchone(self) -> Any:
        return self._raw.fetchone()

    def fetchall(self) -> list[Any]:
        return list(self._raw.fetchall())

    @property
    def rowcount(self) -> int:
        return int(getattr(self._raw, "rowcount", 0) or 0)


class CompatConnection:
    def __init__(self, raw: Any, dialect: Dialect) -> None:
        self.raw = raw
        self.dialect = dialect

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> CompatCursor:
        cursor = self.cursor()
        cursor.execute(sql, params)
        return cursor

    def cursor(self) -> CompatCursor:
        return CompatCursor(self.raw.cursor(), self.dialect)

    def executescript(self, script: str) -> None:
        for statement in split_sql_script(script):
            self.execute(statement)

    def commit(self) -> None:
        self.raw.commit()

    def rollback(self) -> None:
        self.raw.rollback()

    def close(self) -> None:
        self.raw.close()

    def __enter__(self) -> CompatConnection:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        self.close()


def _row_mapping(row: Mapping[str, Any] | Any) -> dict[str, Any]:
    if isinstance(row, dict):
        return row
    return dict(row)


def _table_columns(conn: CompatConnection, table: str) -> set[str]:
    if conn.dialect == "sqlite":
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        return {str(_row_mapping(row)["name"]) for row in rows}
    rows = conn.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = ?
        """,
        (table,),
    ).fetchall()
    return {str(_row_mapping(row)["column_name"]) for row in rows}


SR_CARD_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("stability_days", "stability_days REAL NOT NULL DEFAULT 1.0", "stability_days REAL NOT NULL DEFAULT 1.0"),
    ("interval_days", "interval_days INTEGER NOT NULL DEFAULT 0", "interval_days INTEGER NOT NULL DEFAULT 0"),
    ("next_review_at", "next_review_at TEXT", "next_review_at TEXT"),
    ("last_reviewed_at", "last_reviewed_at TEXT", "last_reviewed_at TEXT"),
    (
        "consecutive_correct",
        "consecutive_correct INTEGER NOT NULL DEFAULT 0",
        "consecutive_correct INTEGER NOT NULL DEFAULT 0",
    ),
    ("last_correct_session_id", "last_correct_session_id TEXT", "last_correct_session_id TEXT"),
    ("attempts", "attempts INTEGER NOT NULL DEFAULT 0", "attempts INTEGER NOT NULL DEFAULT 0"),
    ("correct_count", "correct_count INTEGER NOT NULL DEFAULT 0", "correct_count INTEGER NOT NULL DEFAULT 0"),
    ("miss_count", "miss_count INTEGER NOT NULL DEFAULT 0", "miss_count INTEGER NOT NULL DEFAULT 0"),
)

SR_WEAKNESS_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("stability_days", "stability_days REAL NOT NULL DEFAULT 1.0", "stability_days REAL NOT NULL DEFAULT 1.0"),
    ("interval_days", "interval_days INTEGER NOT NULL DEFAULT 0", "interval_days INTEGER NOT NULL DEFAULT 0"),
    ("next_review_at", "next_review_at TEXT", "next_review_at TEXT"),
    ("last_reviewed_at", "last_reviewed_at TEXT", "last_reviewed_at TEXT"),
    (
        "consecutive_correct",
        "consecutive_correct INTEGER NOT NULL DEFAULT 0",
        "consecutive_correct INTEGER NOT NULL DEFAULT 0",
    ),
    ("last_correct_session_id", "last_correct_session_id TEXT", "last_correct_session_id TEXT"),
)


def _add_column_if_missing(
    conn: CompatConnection,
    table: str,
    column: str,
    sqlite_ddl: str,
    postgres_ddl: str,
) -> None:
    if not _table_exists(conn, table):
        return
    if column in _table_columns(conn, table):
        return
    if conn.dialect == "postgres":
        conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {postgres_ddl}")
        return
    # SQLite migrations follow the existing PRAGMA table_info style.
    conn.execute(f"ALTER TABLE {table} ADD COLUMN {sqlite_ddl}")


def _session_status(row: Mapping[str, Any]) -> str:
    raw = str(row.get("status") or "").strip()
    if raw in {"in_progress", "completed", "abandoned"}:
        return raw
    if row.get("completed_at"):
        return "completed"
    return "in_progress"


def _table_exists_cursor(cur: CompatCursor, table: str) -> bool:
    if cur._dialect == "sqlite":
        row = cur.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table,),
        ).fetchone()
        return row is not None
    row = cur.execute(
        """
        SELECT 1 AS present
        FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = ?
        """,
        (table,),
    ).fetchone()
    return row is not None


def _table_exists(conn: CompatConnection, table: str) -> bool:
    if conn.dialect == "sqlite":
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table,),
        ).fetchone()
        return row is not None
    row = conn.execute(
        """
        SELECT 1 AS present
        FROM information_schema.tables
        WHERE table_schema = 'public' AND table_name = ?
        """,
        (table,),
    ).fetchone()
    return row is not None


class Database:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.path = settings.db_path
        self.database_url = configured_database_url(settings.database_url)
        self.dialect: Dialect = dialect_for_url(self.database_url)
        self.settings.microlearn_data_dir.mkdir(parents=True, exist_ok=True)
        self.settings.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def connect(self) -> CompatConnection:
        if self.dialect == "postgres":
            import psycopg
            from psycopg.rows import dict_row

            assert self.database_url is not None
            raw = psycopg.connect(
                normalize_database_url(self.database_url),
                row_factory=dict_row,
                **postgres_connect_kwargs(),
            )
            return CompatConnection(raw, "postgres")
        raw_sqlite = sqlite3.connect(self.path, check_same_thread=False)
        raw_sqlite.row_factory = sqlite3.Row
        raw_sqlite.execute("PRAGMA foreign_keys = ON")
        return CompatConnection(raw_sqlite, "sqlite")

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            self._migrate(conn)
            conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_cards_topic ON cards(topic);
                CREATE INDEX IF NOT EXISTS idx_weaknesses_open ON weaknesses(resolved, miss_count, last_missed_at);
                CREATE INDEX IF NOT EXISTS idx_weaknesses_deck ON weaknesses(deck_id, resolved);
                CREATE INDEX IF NOT EXISTS idx_decks_user ON decks(user_id);
                CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
                CREATE INDEX IF NOT EXISTS idx_weaknesses_user ON weaknesses(user_id, resolved);
                CREATE INDEX IF NOT EXISTS idx_users_provider ON users(provider, provider_sub);
                CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_sessions_user_completed ON sessions(user_id, completed_at);
                CREATE INDEX IF NOT EXISTS idx_cards_next_review ON cards(next_review_at);
                CREATE INDEX IF NOT EXISTS idx_sessions_user_status ON sessions(user_id, status, started_at);
                """
            )
            conn.commit()

    def _migrate(self, conn: CompatConnection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                provider_sub TEXT NOT NULL,
                email TEXT,
                display_name TEXT,
                created_at TEXT NOT NULL,
                last_login_at TEXT NOT NULL,
                UNIQUE (provider, provider_sub)
            );
            """
        )
        if _table_exists(conn, "cards"):
            card_columns = _table_columns(conn, "cards")
            if "topic" not in card_columns:
                conn.execute("ALTER TABLE cards ADD COLUMN topic TEXT NOT NULL DEFAULT 'General'")
            conn.execute(
                """
                UPDATE cards
                SET topic = 'General'
                WHERE topic IS NULL OR TRIM(topic) = ''
                """
            )
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS weaknesses (
                card_id TEXT PRIMARY KEY,
                deck_id TEXT NOT NULL,
                miss_count INTEGER NOT NULL DEFAULT 0,
                last_wrong_answer TEXT,
                last_missed_at TEXT,
                resolved INTEGER NOT NULL DEFAULT 0,
                resolved_at TEXT,
                user_id TEXT,
                FOREIGN KEY (card_id) REFERENCES cards(id),
                FOREIGN KEY (deck_id) REFERENCES decks(id)
            );
            CREATE INDEX IF NOT EXISTS idx_cards_topic ON cards(topic);
            CREATE INDEX IF NOT EXISTS idx_weaknesses_open ON weaknesses(resolved, miss_count, last_missed_at);
            CREATE INDEX IF NOT EXISTS idx_weaknesses_deck ON weaknesses(deck_id, resolved);
            """
        )
        for table in ("decks", "sessions", "weaknesses"):
            if _table_exists(conn, table) and "user_id" not in _table_columns(conn, table):
                conn.execute(f"ALTER TABLE {table} ADD COLUMN user_id TEXT")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                event_id TEXT NOT NULL UNIQUE,
                user_id TEXT NOT NULL,
                event_name TEXT NOT NULL,
                session_id TEXT,
                properties_json TEXT NOT NULL,
                client_ts TEXT,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_sessions_user_completed ON sessions(user_id, completed_at);
            """
        )
        self._migrate_spaced_repetition(conn)
        self._migrate_session_history(conn)
        self._migrate_user_preferences(conn)
        self._migrate_deck_starter_flag(conn)

    def _migrate_spaced_repetition(self, conn: CompatConnection) -> None:
        for column, sqlite_ddl, postgres_ddl in SR_CARD_COLUMNS:
            _add_column_if_missing(conn, "cards", column, sqlite_ddl, postgres_ddl)
        for column, sqlite_ddl, postgres_ddl in SR_WEAKNESS_COLUMNS:
            _add_column_if_missing(conn, "weaknesses", column, sqlite_ddl, postgres_ddl)
        _add_column_if_missing(
            conn,
            "session_answers",
            "guessed",
            "guessed INTEGER NOT NULL DEFAULT 0",
            "guessed INTEGER NOT NULL DEFAULT 0",
        )
        if _table_exists(conn, "cards"):
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_cards_next_review ON cards(next_review_at)
                """
            )
            self._backfill_spaced_repetition(conn)

    def _migrate_session_history(self, conn: CompatConnection) -> None:
        if not _table_exists(conn, "sessions"):
            return
        status_missing = "status" not in _table_columns(conn, "sessions")
        _add_column_if_missing(
            conn,
            "sessions",
            "status",
            "status TEXT NOT NULL DEFAULT 'in_progress'",
            "status TEXT NOT NULL DEFAULT 'in_progress'",
        )
        _add_column_if_missing(
            conn,
            "sessions",
            "updated_at",
            "updated_at TEXT",
            "updated_at TEXT",
        )
        _add_column_if_missing(
            conn,
            "sessions",
            "mode",
            "mode TEXT NOT NULL DEFAULT 'deck'",
            "mode TEXT NOT NULL DEFAULT 'deck'",
        )
        _add_column_if_missing(
            conn,
            "sessions",
            "client_session_id",
            "client_session_id TEXT",
            "client_session_id TEXT",
        )
        conn.execute(
            """
            UPDATE sessions
            SET status = 'completed'
            WHERE completed_at IS NOT NULL
              AND (status IS NULL OR status = '' OR status = 'in_progress')
            """
        )
        if status_missing:
            # Pre-Wave-3A unfinished rounds were never resumable; keep them from
            # resurfacing as in_progress after the status column is added.
            conn.execute(
                """
                UPDATE sessions
                SET status = 'abandoned'
                WHERE (completed_at IS NULL OR TRIM(completed_at) = '')
                  AND (status IS NULL OR status = '' OR status = 'in_progress')
                """
            )
        else:
            conn.execute(
                """
                UPDATE sessions
                SET status = 'in_progress'
                WHERE (completed_at IS NULL OR TRIM(completed_at) = '')
                  AND (status IS NULL OR status = '')
                """
            )
        conn.execute(
            """
            UPDATE sessions
            SET elapsed_seconds = 0
            WHERE elapsed_seconds IS NULL
            """
        )
        conn.execute(
            """
            UPDATE sessions
            SET updated_at = COALESCE(completed_at, started_at)
            WHERE updated_at IS NULL OR TRIM(updated_at) = ''
            """
        )
        conn.execute(
            """
            UPDATE sessions
            SET mode = 'deck'
            WHERE mode IS NULL OR TRIM(mode) = ''
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sessions_user_status ON sessions(user_id, status, started_at)
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_sessions_client_session_id ON sessions(client_session_id)
            """
        )

    def _migrate_deck_starter_flag(self, conn: CompatConnection) -> None:
        if not _table_exists(conn, "decks"):
            return
        _add_column_if_missing(
            conn,
            "decks",
            "is_starter",
            "is_starter INTEGER NOT NULL DEFAULT 0",
            "is_starter INTEGER NOT NULL DEFAULT 0",
        )
        conn.execute(
            """
            UPDATE decks
            SET is_starter = 1
            WHERE COALESCE(is_starter, 0) = 0
              AND COALESCE(source_filename, '') = 'starter-deck.txt'
              AND stored_path IS NULL
              AND COALESCE(extracted_text, '') = 'Starter deck'
            """
        )

    def _migrate_user_preferences(self, conn: CompatConnection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS user_preferences (
                user_id TEXT PRIMARY KEY,
                daily_goal_rounds INTEGER NOT NULL DEFAULT 1,
                reminder_enabled INTEGER NOT NULL DEFAULT 0,
                reminder_hour INTEGER NOT NULL DEFAULT 8,
                reminder_minute INTEGER NOT NULL DEFAULT 30,
                timezone TEXT NOT NULL DEFAULT 'UTC',
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            """
        )

    def _backfill_spaced_repetition(self, conn: CompatConnection) -> None:
        if not _table_exists(conn, "cards"):
            return
        card_columns = _table_columns(conn, "cards")
        if "attempts" not in card_columns:
            return
        answers_exist = _table_exists(conn, "session_answers")
        weaknesses_exist = _table_exists(conn, "weaknesses")
        rows = conn.execute("SELECT * FROM cards").fetchall()
        for raw in rows:
            card = _row_mapping(raw)
            card_id = str(card["id"])
            attempts = int(card.get("attempts") or 0)
            times_seen = int(card.get("times_seen") or 0)
            if attempts > 0:
                continue
            answer_attempts = 0
            answer_correct = 0
            answer_misses = 0
            last_correct_session_id = None
            consecutive = 0
            last_reviewed = card.get("last_seen_at")
            last_was_correct: bool | None = None
            if answers_exist:
                answer_rows = conn.execute(
                    """
                    SELECT session_id, is_correct, answered_at
                    FROM session_answers
                    WHERE card_id = ?
                    ORDER BY answered_at ASC
                    """,
                    (card_id,),
                ).fetchall()
                for answer_raw in answer_rows:
                    answer = _row_mapping(answer_raw)
                    answer_attempts += 1
                    last_reviewed = answer.get("answered_at") or last_reviewed
                    if int(answer.get("is_correct") or 0):
                        answer_correct += 1
                        consecutive += 1
                        last_correct_session_id = str(answer["session_id"])
                        last_was_correct = True
                    else:
                        answer_misses += 1
                        consecutive = 0
                        last_was_correct = False
            weakness_misses = 0
            unresolved = False
            if weaknesses_exist:
                weakness_row = conn.execute(
                    "SELECT miss_count, resolved, last_missed_at FROM weaknesses WHERE card_id = ?",
                    (card_id,),
                ).fetchone()
                if weakness_row is not None:
                    weakness = _row_mapping(weakness_row)
                    weakness_misses = int(weakness.get("miss_count") or 0)
                    unresolved = int(weakness.get("resolved") or 0) == 0
                    last_reviewed = last_reviewed or weakness.get("last_missed_at")
            attempts = max(times_seen, answer_attempts)
            correct_count = max(int(card.get("times_correct") or 0), answer_correct)
            miss_count = max(weakness_misses, answer_misses, max(0, attempts - correct_count))
            if attempts <= 0 and not unresolved:
                continue
            due_flag = int(card.get("due") or 0) == 1
            interval_days = 0
            stability_days = 1.0
            next_review_at = card.get("next_review_at")
            if last_was_correct is False or unresolved or due_flag:
                interval_days = 0
                stability_days = 1.0
                next_review_at = last_reviewed or isoformat_utc(utcnow())
                consecutive = 0 if last_was_correct is False or unresolved else consecutive
            elif last_was_correct is True:
                interval_days = interval_for_streak(max(consecutive, 1))
                stability_days = float(interval_days)
                reviewed = parse_utc(str(last_reviewed) if last_reviewed else None) or utcnow()
                next_review_at = isoformat_utc(reviewed + timedelta(days=interval_days))
            conn.execute(
                """
                UPDATE cards
                SET attempts = ?,
                    correct_count = ?,
                    miss_count = ?,
                    consecutive_correct = ?,
                    last_correct_session_id = ?,
                    last_reviewed_at = COALESCE(last_reviewed_at, ?),
                    interval_days = ?,
                    stability_days = ?,
                    next_review_at = COALESCE(next_review_at, ?),
                    due = ?
                WHERE id = ?
                """,
                (
                    attempts,
                    correct_count,
                    miss_count,
                    consecutive,
                    last_correct_session_id,
                    last_reviewed,
                    interval_days,
                    stability_days,
                    next_review_at,
                    1 if (due_flag or unresolved or last_was_correct is False) else 0,
                    card_id,
                ),
            )
            if weaknesses_exist:
                conn.execute(
                    """
                    UPDATE weaknesses
                    SET stability_days = ?,
                        interval_days = ?,
                        next_review_at = ?,
                        last_reviewed_at = COALESCE(last_reviewed_at, ?),
                        consecutive_correct = ?,
                        last_correct_session_id = ?
                    WHERE card_id = ?
                    """,
                    (
                        stability_days,
                        interval_days,
                        next_review_at,
                        last_reviewed,
                        consecutive,
                        last_correct_session_id,
                        card_id,
                    ),
                )

    @contextmanager
    def cursor(self) -> Iterator[CompatCursor]:
        with _lock:
            conn = self.connect()
            try:
                cur = conn.cursor()
                yield cur
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _user_from_row(self, row: Mapping[str, Any] | Any) -> User:
        data = _row_mapping(row)
        return User(
            id=str(data["id"]),
            provider=str(data["provider"]),
            provider_sub=str(data["provider_sub"]),
            email=str(data["email"]) if data.get("email") else None,
            display_name=str(data["display_name"]) if data.get("display_name") else None,
            created_at=str(data["created_at"]),
            last_login_at=str(data["last_login_at"]),
        )

    def get_user(self, user_id: str) -> User | None:
        with self.cursor() as cur:
            cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
            row = cur.fetchone()
        return self._user_from_row(row) if row else None

    def get_user_by_provider(self, provider: str, provider_sub: str) -> User | None:
        with self.cursor() as cur:
            cur.execute(
                "SELECT * FROM users WHERE provider = ? AND provider_sub = ?",
                (provider, provider_sub),
            )
            row = cur.fetchone()
        return self._user_from_row(row) if row else None

    def upsert_oauth_user(
        self,
        *,
        provider: str,
        provider_sub: str,
        email: str | None,
        display_name: str | None,
    ) -> User:
        now = iso()
        existing = self.get_user_by_provider(provider, provider_sub)
        if existing is None:
            user_id = new_id()
            with self.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (
                        id, provider, provider_sub, email, display_name, created_at, last_login_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (user_id, provider, provider_sub, email, display_name, now, now),
                )
            user = self.get_user(user_id)
            assert user is not None
            return user
        next_email = email if email else existing.email
        next_name = display_name if display_name else existing.display_name
        with self.cursor() as cur:
            cur.execute(
                """
                UPDATE users
                SET email = ?, display_name = ?, last_login_at = ?
                WHERE id = ?
                """,
                (next_email, next_name, now, existing.id),
            )
        user = self.get_user(existing.id)
        assert user is not None
        return user

    def complete_oauth_sign_in(
        self,
        *,
        provider: str,
        provider_sub: str,
        email: str | None,
        display_name: str | None,
        guest_user_id: str | None = None,
    ) -> OAuthSignInResult:
        now = iso()
        guest_linked = False
        linked_decks_count = 0
        with self.cursor() as cur:
            cur.execute(
                "SELECT * FROM users WHERE provider = ? AND provider_sub = ?",
                (provider, provider_sub),
            )
            existing = cur.fetchone()
            if existing is None:
                user_id = new_id()
                cur.execute(
                    """
                    INSERT INTO users (
                        id, provider, provider_sub, email, display_name, created_at, last_login_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (user_id, provider, provider_sub, email, display_name, now, now),
                )
            else:
                existing_user = self._user_from_row(existing)
                user_id = existing_user.id
                next_email = email if email else existing_user.email
                next_name = display_name if display_name else existing_user.display_name
                cur.execute(
                    """
                    UPDATE users
                    SET email = ?, display_name = ?, last_login_at = ?
                    WHERE id = ?
                    """,
                    (next_email, next_name, now, user_id),
                )
            if guest_user_id:
                guest_linked, linked_decks_count = self._migrate_guest_to_user(cur, guest_user_id, user_id)
            cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
            row = cur.fetchone()
        assert row is not None
        return OAuthSignInResult(
            user=self._user_from_row(row),
            guest_linked=guest_linked,
            linked_decks_count=linked_decks_count,
        )

    def _migrate_guest_to_user(
        self, cur: CompatCursor, guest_user_id: str, target_user_id: str
    ) -> tuple[bool, int]:
        if guest_user_id == target_user_id:
            return False, 0
        cur.execute("SELECT * FROM users WHERE id = ?", (guest_user_id,))
        guest_row = cur.fetchone()
        if guest_row is None:
            return False, 0
        guest = self._user_from_row(guest_row)
        if guest.provider != "guest":
            return False, 0
        cur.execute("SELECT COUNT(*) AS deck_count FROM decks WHERE user_id = ?", (guest_user_id,))
        count_row = cur.fetchone()
        linked_decks_count = int(_row_mapping(count_row)["deck_count"]) if count_row is not None else 0
        cur.execute(
            "UPDATE decks SET user_id = ? WHERE user_id = ?",
            (target_user_id, guest_user_id),
        )
        cur.execute(
            "UPDATE sessions SET user_id = ? WHERE user_id = ?",
            (target_user_id, guest_user_id),
        )
        # card_id is the weaknesses primary key, so reassigning user_id cannot
        # collide with the destination account's existing rows.
        cur.execute(
            "UPDATE weaknesses SET user_id = ? WHERE user_id = ?",
            (target_user_id, guest_user_id),
        )
        cur.execute(
            "UPDATE events SET user_id = ? WHERE user_id = ?",
            (target_user_id, guest_user_id),
        )
        if _table_exists_cursor(cur, "user_preferences"):
            cur.execute("SELECT user_id FROM user_preferences WHERE user_id = ?", (target_user_id,))
            target_prefs = cur.fetchone()
            if target_prefs is None:
                cur.execute(
                    "UPDATE user_preferences SET user_id = ? WHERE user_id = ?",
                    (target_user_id, guest_user_id),
                )
            else:
                cur.execute("DELETE FROM user_preferences WHERE user_id = ?", (guest_user_id,))
        cur.execute("DELETE FROM users WHERE id = ? AND provider = 'guest'", (guest_user_id,))
        return True, linked_decks_count

    def create_guest_user(self) -> User:
        return self.upsert_oauth_user(
            provider="guest",
            provider_sub=new_id(),
            email=None,
            display_name="Guest",
        )

    def delete_user(self, user_id: str) -> None:
        stored_paths: list[str] = []
        with self.cursor() as cur:
            cur.execute("SELECT id, stored_path FROM decks WHERE user_id = ?", (user_id,))
            decks = [dict(row) for row in cur.fetchall()]
            deck_ids = [str(deck["id"]) for deck in decks]
            stored_paths = [str(deck["stored_path"]) for deck in decks if deck.get("stored_path")]
            cur.execute("SELECT id FROM sessions WHERE user_id = ?", (user_id,))
            session_ids = [str(row["id"]) for row in cur.fetchall()]
            if session_ids:
                placeholders = ",".join("?" for _ in session_ids)
                cur.execute(
                    f"DELETE FROM session_answers WHERE session_id IN ({placeholders})",
                    tuple(session_ids),
                )
            cur.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            if deck_ids:
                placeholders = ",".join("?" for _ in deck_ids)
                cur.execute(
                    f"DELETE FROM weaknesses WHERE deck_id IN ({placeholders}) OR user_id = ?",
                    (*deck_ids, user_id),
                )
                cur.execute(
                    f"DELETE FROM cards WHERE deck_id IN ({placeholders})",
                    tuple(deck_ids),
                )
            else:
                cur.execute("DELETE FROM weaknesses WHERE user_id = ?", (user_id,))
            cur.execute("DELETE FROM decks WHERE user_id = ?", (user_id,))
            cur.execute("DELETE FROM events WHERE user_id = ?", (user_id,))
            cur.execute("DELETE FROM user_preferences WHERE user_id = ?", (user_id,))
            cur.execute("DELETE FROM users WHERE id = ?", (user_id,))
        for stored in stored_paths:
            path = Path(stored)
            if path.exists() and path.is_file():
                path.unlink()

    def create_deck(
        self,
        *,
        title: str,
        source_filename: str,
        source_type: str,
        stored_path: str | None,
        user_id: str,
        is_starter: bool = False,
    ) -> dict[str, Any]:
        deck_id = new_id()
        created_at = iso()
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT INTO decks (
                    id, title, source_filename, source_type, status,
                    error_message, stored_path, extracted_text, created_at, user_id, is_starter
                ) VALUES (?, ?, ?, ?, 'processing', NULL, ?, NULL, ?, ?, ?)
                """,
                (
                    deck_id,
                    title,
                    source_filename,
                    source_type,
                    stored_path,
                    created_at,
                    user_id,
                    1 if is_starter else 0,
                ),
            )
        deck = self.get_deck(deck_id)
        assert deck is not None
        return deck

    def get_deck(
        self, deck_id: str, user_id: str | None = None, now: datetime | None = None
    ) -> dict[str, Any] | None:
        query = DECK_SELECT + " WHERE d.id = ?"
        params: tuple[Any, ...] = (deck_id,)
        if user_id is not None:
            query += " AND d.user_id = ?"
            params = (deck_id, user_id)
        with self.cursor() as cur:
            cur.execute(query, params)
            row = cur.fetchone()
        if row is None:
            return None
        return self._deck_out(dict(row), now=now)

    def list_decks(self, user_id: str, now: datetime | None = None) -> list[dict[str, Any]]:
        with self.cursor() as cur:
            cur.execute(
                DECK_SELECT
                + " WHERE d.user_id = ? AND COALESCE(d.is_starter, 0) = 0"
                + " ORDER BY d.created_at DESC",
                (user_id,),
            )
            rows = [dict(r) for r in cur.fetchall()]
        return [self._deck_out(row, now=now) for row in rows]

    def _deck_out(self, row: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
        instant = now or utcnow()
        return {
            "id": row["id"],
            "title": row["title"],
            "source_filename": row["source_filename"],
            "source_type": row["source_type"],
            "status": row["status"],
            "card_count": int(row["card_count"]),
            "due_count": self.count_due_cards_for_deck(str(row["id"]), instant),
            "created_at": row["created_at"],
            "error_message": row["error_message"],
            "stored_path": row["stored_path"],
            "extracted_text": row["extracted_text"],
            "user_id": row.get("user_id"),
            "is_starter": bool(int(row.get("is_starter") or 0)),
        }

    def mark_deck_ready(self, deck_id: str, extracted_text: str, title: str | None = None) -> None:
        with self.cursor() as cur:
            if title:
                cur.execute(
                    """
                    UPDATE decks
                    SET status = 'ready', extracted_text = ?, error_message = NULL, title = ?
                    WHERE id = ?
                    """,
                    (extracted_text, title, deck_id),
                )
            else:
                cur.execute(
                    """
                    UPDATE decks
                    SET status = 'ready', extracted_text = ?, error_message = NULL
                    WHERE id = ?
                    """,
                    (extracted_text, deck_id),
                )

    def update_deck_title(self, deck_id: str, title: str) -> None:
        with self.cursor() as cur:
            cur.execute("UPDATE decks SET title = ? WHERE id = ?", (title, deck_id))

    def mark_deck_failed(self, deck_id: str, error_message: str) -> None:
        with self.cursor() as cur:
            cur.execute(
                """
                UPDATE decks
                SET status = 'failed', error_message = ?
                WHERE id = ?
                """,
                (error_message, deck_id),
            )

    def insert_cards(self, deck_id: str, payloads: list[dict[str, Any]]) -> None:
        with self.cursor() as cur:
            for payload in payloads:
                card_id = payload.get("id") or new_id()
                stored = dict(payload)
                stored["id"] = card_id
                topic = str(stored.get("topic") or "General").strip() or "General"
                stored["topic"] = topic
                cur.execute(
                    """
                    INSERT INTO cards (
                        id, deck_id, card_type, payload_json, topic, priority, due
                    ) VALUES (?, ?, ?, ?, ?, 50, 1)
                    """,
                    (card_id, deck_id, stored["type"], json.dumps(stored), topic),
                )

    def get_card(self, card_id: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            cur.execute("SELECT * FROM cards WHERE id = ?", (card_id,))
            row = cur.fetchone()
        if row is None:
            return None
        return self._card_out(dict(row))

    def list_ready_cards(self, deck_id: str | None = None, user_id: str | None = None) -> list[dict[str, Any]]:
        query = """
            SELECT c.* FROM cards c
            JOIN decks d ON d.id = c.deck_id
            WHERE d.status = 'ready'
        """
        params: list[Any] = []
        if user_id is not None:
            query += " AND d.user_id = ?"
            params.append(user_id)
        if deck_id:
            query += " AND c.deck_id = ?"
            params.append(deck_id)
        else:
            query += " AND COALESCE(d.is_starter, 0) = 0"
        query += " ORDER BY c.due DESC, c.priority DESC, COALESCE(c.last_seen_at, '') ASC"
        with self.cursor() as cur:
            cur.execute(query, tuple(params))
            rows = [dict(r) for r in cur.fetchall()]
        return [self._card_out(row) for row in rows]

    def _card_out(self, row: dict[str, Any]) -> dict[str, Any]:
        payload = json.loads(row["payload_json"])
        topic = str(row.get("topic") or payload.get("topic") or "General").strip() or "General"
        payload["topic"] = topic
        row["payload"] = payload
        row["topic"] = topic
        return row

    def create_session(
        self,
        *,
        deck_id: str | None,
        deck_title: str,
        card_ids: list[str],
        retry_of_session_id: str | None = None,
        user_id: str,
        mode: str = "deck",
        client_session_id: str | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
        elapsed_seconds: float | int | None = None,
        status: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        resolved_id = session_id or new_id()
        started = started_at or iso()
        resolved_status = status or ("completed" if completed_at else "in_progress")
        updated_at = completed_at or started
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT INTO sessions (
                    id, deck_id, deck_title, card_ids_json, started_at, completed_at,
                    elapsed_seconds, retry_of_session_id, user_id, status, updated_at,
                    mode, client_session_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    resolved_id,
                    deck_id,
                    deck_title,
                    json.dumps(card_ids),
                    started,
                    completed_at,
                    0 if elapsed_seconds is None else elapsed_seconds,
                    retry_of_session_id,
                    user_id,
                    resolved_status,
                    updated_at,
                    mode,
                    client_session_id,
                ),
            )
        session = self.get_session(resolved_id)
        assert session is not None
        return session

    def get_session(self, session_id: str, user_id: str | None = None) -> dict[str, Any] | None:
        query = "SELECT * FROM sessions WHERE id = ?"
        params: tuple[Any, ...] = (session_id,)
        if user_id is not None:
            query += " AND user_id = ?"
            params = (session_id, user_id)
        with self.cursor() as cur:
            cur.execute(query, params)
            row = cur.fetchone()
        if row is None:
            return None
        data = dict(row)
        data["card_ids"] = json.loads(data["card_ids_json"])
        data["status"] = _session_status(data)
        data["mode"] = str(data.get("mode") or "deck")
        if data.get("elapsed_seconds") is None:
            data["elapsed_seconds"] = 0
        return data

    def record_answer(
        self,
        *,
        session_id: str,
        card_id: str,
        is_correct: bool,
        answer: dict[str, Any],
        explanation: str,
        correct_answer: str,
        deck_id: str,
        your_answer: str,
        user_id: str,
        guessed: bool = False,
        now: datetime | None = None,
    ) -> None:
        instant = now or utcnow()
        now_iso = isoformat_utc(instant)
        with self.cursor() as cur:
            cur.execute("SELECT * FROM cards WHERE id = ?", (card_id,))
            card_row = cur.fetchone()
            if card_row is None:
                return
            card = dict(card_row)
            state = review_state_from_row(card)
            cur.execute(
                "SELECT resolved FROM weaknesses WHERE card_id = ?",
                (card_id,),
            )
            weakness_row = cur.fetchone()
            has_open_weakness = weakness_row is not None and int(dict(weakness_row).get("resolved") or 0) == 0
            stored_answer = dict(answer)
            stored_answer["sr_before"] = {
                "consecutive_correct": state.consecutive_correct,
                "last_correct_session_id": state.last_correct_session_id,
                "interval_days": state.interval_days,
                "stability_days": state.stability_days,
                "next_review_at": isoformat_utc(state.next_review_at) if state.next_review_at else None,
            }
            update = apply_review(
                state,
                is_correct=is_correct,
                guessed=guessed and is_correct,
                session_id=session_id,
                now=instant,
                has_open_weakness=has_open_weakness,
            )
            cur.execute(
                """
                INSERT INTO session_answers (
                    id, session_id, card_id, is_correct, answer_json,
                    explanation, correct_answer, answered_at, guessed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    session_id,
                    card_id,
                    1 if is_correct else 0,
                    json.dumps(stored_answer),
                    explanation,
                    correct_answer,
                    now_iso,
                    1 if guessed and is_correct else 0,
                ),
            )
            self._write_review_update(cur, card_id, update, now_iso, is_correct=is_correct)
            if is_correct:
                if update.clears_weakness:
                    cur.execute(
                        """
                        UPDATE weaknesses
                        SET resolved = 1,
                            resolved_at = ?,
                            stability_days = ?,
                            interval_days = ?,
                            next_review_at = ?,
                            last_reviewed_at = ?,
                            consecutive_correct = ?,
                            last_correct_session_id = ?
                        WHERE card_id = ? AND resolved = 0
                        """,
                        (
                            now_iso,
                            update.stability_days,
                            update.interval_days,
                            isoformat_utc(update.next_review_at),
                            now_iso,
                            update.consecutive_correct,
                            update.last_correct_session_id,
                            card_id,
                        ),
                    )
                elif has_open_weakness:
                    cur.execute(
                        """
                        UPDATE weaknesses
                        SET stability_days = ?,
                            interval_days = ?,
                            next_review_at = ?,
                            last_reviewed_at = ?,
                            consecutive_correct = ?,
                            last_correct_session_id = ?
                        WHERE card_id = ? AND resolved = 0
                        """,
                        (
                            update.stability_days,
                            update.interval_days,
                            isoformat_utc(update.next_review_at),
                            now_iso,
                            update.consecutive_correct,
                            update.last_correct_session_id,
                            card_id,
                        ),
                    )
            else:
                cur.execute(
                    """
                    INSERT INTO weaknesses (
                        card_id, deck_id, miss_count, last_wrong_answer,
                        last_missed_at, resolved, resolved_at, user_id,
                        stability_days, interval_days, next_review_at,
                        last_reviewed_at, consecutive_correct, last_correct_session_id
                    ) VALUES (?, ?, 1, ?, ?, 0, NULL, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(card_id) DO UPDATE SET
                        miss_count = weaknesses.miss_count + 1,
                        last_wrong_answer = excluded.last_wrong_answer,
                        last_missed_at = excluded.last_missed_at,
                        resolved = 0,
                        resolved_at = NULL,
                        deck_id = excluded.deck_id,
                        user_id = excluded.user_id,
                        stability_days = excluded.stability_days,
                        interval_days = excluded.interval_days,
                        next_review_at = excluded.next_review_at,
                        last_reviewed_at = excluded.last_reviewed_at,
                        consecutive_correct = excluded.consecutive_correct,
                        last_correct_session_id = excluded.last_correct_session_id
                    """,
                    (
                        card_id,
                        deck_id,
                        your_answer,
                        now_iso,
                        user_id,
                        update.stability_days,
                        update.interval_days,
                        isoformat_utc(update.next_review_at),
                        now_iso,
                        update.consecutive_correct,
                        update.last_correct_session_id,
                    ),
                )

    def _write_review_update(
        self,
        cur: CompatCursor,
        card_id: str,
        update: ReviewUpdate,
        now_iso: str,
        *,
        is_correct: bool,
    ) -> None:
        if is_correct:
            cur.execute(
                """
                UPDATE cards
                SET due = ?,
                    priority = CASE WHEN priority - 20 < 0 THEN 0 ELSE priority - 20 END,
                    times_seen = times_seen + 1,
                    times_correct = times_correct + 1,
                    last_seen_at = ?,
                    stability_days = ?,
                    interval_days = ?,
                    next_review_at = ?,
                    last_reviewed_at = ?,
                    consecutive_correct = ?,
                    last_correct_session_id = ?,
                    attempts = ?,
                    correct_count = ?,
                    miss_count = ?
                WHERE id = ?
                """,
                (
                    1 if update.due else 0,
                    now_iso,
                    update.stability_days,
                    update.interval_days,
                    isoformat_utc(update.next_review_at),
                    now_iso,
                    update.consecutive_correct,
                    update.last_correct_session_id,
                    update.attempts,
                    update.correct_count,
                    update.miss_count,
                    card_id,
                ),
            )
            return
        cur.execute(
            """
            UPDATE cards
            SET due = 1,
                priority = priority + 30,
                times_seen = times_seen + 1,
                last_seen_at = ?,
                stability_days = ?,
                interval_days = ?,
                next_review_at = ?,
                last_reviewed_at = ?,
                consecutive_correct = ?,
                last_correct_session_id = ?,
                attempts = ?,
                correct_count = ?,
                miss_count = ?
            WHERE id = ?
            """,
            (
                now_iso,
                update.stability_days,
                update.interval_days,
                isoformat_utc(update.next_review_at),
                now_iso,
                update.consecutive_correct,
                update.last_correct_session_id,
                update.attempts,
                update.correct_count,
                update.miss_count,
                card_id,
            ),
        )

    def mark_answer_guessed(
        self,
        *,
        session_id: str,
        card_id: str,
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        instant = now or utcnow()
        now_iso = isoformat_utc(instant)
        with self.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM session_answers
                WHERE session_id = ? AND card_id = ?
                """,
                (session_id, card_id),
            )
            answer_row = cur.fetchone()
            if answer_row is None:
                return None
            answer = dict(answer_row)
            if not int(answer.get("is_correct") or 0):
                return answer
            if int(answer.get("guessed") or 0):
                return answer
            cur.execute(
                "UPDATE session_answers SET guessed = 1 WHERE session_id = ? AND card_id = ?",
                (session_id, card_id),
            )
            answer["guessed"] = 1
            cur.execute(
                """
                SELECT session_id FROM session_answers
                WHERE card_id = ?
                ORDER BY answered_at DESC, id DESC
                LIMIT 1
                """,
                (card_id,),
            )
            latest_row = cur.fetchone()
            latest_session_id = str(dict(latest_row)["session_id"]) if latest_row is not None else None
            if latest_session_id != session_id:
                # Older answers can be marked guessed for scoring without rewinding a newer schedule.
                return answer
            cur.execute("SELECT * FROM cards WHERE id = ?", (card_id,))
            card_row = cur.fetchone()
            if card_row is None:
                return answer
            card = dict(card_row)
            state = review_state_from_row(card)
            raw_answer = answer.get("answer_json")
            parsed: dict[str, Any] = json.loads(raw_answer) if isinstance(raw_answer, str) else {}
            before_raw = parsed.get("sr_before")
            before: dict[str, Any] = before_raw if isinstance(before_raw, dict) else {}
            previous_consecutive = int(before.get("consecutive_correct") or 0)
            previous_session = before.get("last_correct_session_id")
            previous_session_id = str(previous_session) if previous_session else None
            cur.execute(
                """
                SELECT resolved, last_correct_session_id
                FROM weaknesses
                WHERE card_id = ?
                """,
                (card_id,),
            )
            weakness_row = cur.fetchone()
            reopen_weakness = False
            if weakness_row is not None:
                weakness = dict(weakness_row)
                resolved = int(weakness.get("resolved") or 0) == 1
                cleared_by_this_session = str(weakness.get("last_correct_session_id") or "") == session_id
                reopen_weakness = resolved and cleared_by_this_session
            update = downgrade_correct_to_guess(
                state,
                session_id=session_id,
                now=instant,
                previous_consecutive=previous_consecutive,
                previous_last_correct_session_id=previous_session_id,
                reopen_weakness=reopen_weakness,
            )
            cur.execute(
                """
                UPDATE cards
                SET due = 0,
                    stability_days = ?,
                    interval_days = ?,
                    next_review_at = ?,
                    last_reviewed_at = ?,
                    consecutive_correct = ?,
                    last_correct_session_id = ?
                WHERE id = ?
                """,
                (
                    update.stability_days,
                    update.interval_days,
                    isoformat_utc(update.next_review_at),
                    now_iso,
                    update.consecutive_correct,
                    update.last_correct_session_id,
                    card_id,
                ),
            )
            if reopen_weakness:
                cur.execute(
                    """
                    UPDATE weaknesses
                    SET resolved = 0,
                        resolved_at = NULL,
                        stability_days = ?,
                        interval_days = ?,
                        next_review_at = ?,
                        last_reviewed_at = ?,
                        consecutive_correct = 0,
                        last_correct_session_id = ?
                    WHERE card_id = ? AND resolved = 1 AND last_correct_session_id = ?
                    """,
                    (
                        update.stability_days,
                        update.interval_days,
                        isoformat_utc(update.next_review_at),
                        now_iso,
                        update.last_correct_session_id,
                        card_id,
                        session_id,
                    ),
                )
            elif weakness_row is not None and int(dict(weakness_row).get("resolved") or 0) == 0:
                cur.execute(
                    """
                    UPDATE weaknesses
                    SET stability_days = ?,
                        interval_days = ?,
                        next_review_at = ?,
                        last_reviewed_at = ?,
                        consecutive_correct = ?,
                        last_correct_session_id = ?
                    WHERE card_id = ? AND resolved = 0
                    """,
                    (
                        update.stability_days,
                        update.interval_days,
                        isoformat_utc(update.next_review_at),
                        now_iso,
                        update.consecutive_correct,
                        update.last_correct_session_id,
                        card_id,
                    ),
                )
            return answer

    def get_answer(self, session_id: str, card_id: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM session_answers
                WHERE session_id = ? AND card_id = ?
                """,
                (session_id, card_id),
            )
            row = cur.fetchone()
        return dict(row) if row else None

    def list_answers(self, session_id: str) -> list[dict[str, Any]]:
        with self.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM session_answers
                WHERE session_id = ?
                ORDER BY answered_at ASC
                """,
                (session_id,),
            )
            return [dict(r) for r in cur.fetchall()]

    def complete_session(
        self,
        session_id: str,
        elapsed_seconds: float,
        completed_at: str | None = None,
    ) -> None:
        finished = completed_at or iso()
        with self.cursor() as cur:
            cur.execute(
                """
                UPDATE sessions
                SET completed_at = ?,
                    elapsed_seconds = ?,
                    status = 'completed',
                    updated_at = ?
                WHERE id = ?
                """,
                (finished, elapsed_seconds, finished, session_id),
            )

    def missed_cards_for_session(self, session_id: str) -> list[dict[str, Any]]:
        session = self.get_session(session_id)
        if session is None:
            return []
        answers = {a["card_id"]: a for a in self.list_answers(session_id)}
        missed: list[dict[str, Any]] = []
        for card_id in session["card_ids"]:
            answer = answers.get(card_id)
            card = self.get_card(card_id)
            if card is None:
                continue
            if answer is None or not answer["is_correct"]:
                missed.append(card)
        return missed

    def list_unresolved_weaknesses(
        self,
        *,
        deck_id: str | None = None,
        topic: str | None = None,
        user_id: str | None = None,
    ) -> list[dict[str, Any]]:
        query = """
            SELECT
                w.card_id,
                w.deck_id,
                w.miss_count,
                w.last_wrong_answer,
                w.last_missed_at,
                c.card_type,
                c.payload_json,
                c.topic,
                d.title AS deck_title
            FROM weaknesses w
            JOIN cards c ON c.id = w.card_id
            JOIN decks d ON d.id = w.deck_id
            WHERE w.resolved = 0
        """
        params: list[Any] = []
        if user_id is not None:
            query += " AND d.user_id = ?"
            params.append(user_id)
        if deck_id:
            query += " AND w.deck_id = ?"
            params.append(deck_id)
        if topic:
            query += " AND c.topic = ?"
            params.append(topic)
        query += " ORDER BY w.miss_count DESC, w.last_missed_at DESC"
        with self.cursor() as cur:
            cur.execute(query, tuple(params))
            rows = [dict(r) for r in cur.fetchall()]
        items: list[dict[str, Any]] = []
        for row in rows:
            payload = json.loads(row["payload_json"])
            topic_value = str(row.get("topic") or payload.get("topic") or "General").strip() or "General"
            payload["topic"] = topic_value
            items.append(
                {
                    "card_id": row["card_id"],
                    "deck_id": row["deck_id"],
                    "deck_title": row["deck_title"],
                    "card_type": row["card_type"],
                    "payload": payload,
                    "topic": topic_value,
                    "your_last_answer": row["last_wrong_answer"] or "",
                    "miss_count": int(row["miss_count"]),
                    "last_missed_at": row["last_missed_at"],
                }
            )
        return items

    def list_completed_session_timestamps(self, user_id: str) -> list[str]:
        with self.cursor() as cur:
            cur.execute(
                """
                SELECT completed_at FROM sessions
                WHERE user_id = ? AND completed_at IS NOT NULL
                ORDER BY completed_at ASC
                """,
                (user_id,),
            )
            rows = cur.fetchall()
        timestamps: list[str] = []
        for row in rows:
            value = _row_mapping(row).get("completed_at")
            if value:
                timestamps.append(str(value))
        return timestamps

    def count_due_cards(self, user_id: str, now: datetime | None = None) -> int:
        instant = now or utcnow()
        cards = self.list_ready_cards(user_id=user_id)
        open_weaknesses = {
            str(item["card_id"]) for item in self.list_unresolved_weaknesses(user_id=user_id)
        }
        due = 0
        for card in cards:
            state = review_state_from_row(card)
            if is_due(
                next_review_at=state.next_review_at,
                now=instant,
                unresolved_weakness=str(card["id"]) in open_weaknesses,
                attempts=state.attempts,
            ):
                due += 1
        return due

    def count_due_cards_for_deck(self, deck_id: str, now: datetime | None = None) -> int:
        instant = now or utcnow()
        cards = self.list_ready_cards(deck_id=deck_id)
        due = 0
        with self.cursor() as cur:
            cur.execute(
                "SELECT card_id FROM weaknesses WHERE deck_id = ? AND resolved = 0",
                (deck_id,),
            )
            open_ids = {str(_row_mapping(row)["card_id"]) for row in cur.fetchall()}
        for card in cards:
            state = review_state_from_row(card)
            if is_due(
                next_review_at=state.next_review_at,
                now=instant,
                unresolved_weakness=str(card["id"]) in open_ids,
                attempts=state.attempts,
            ):
                due += 1
        return due

    def list_answers_for_cards(self, card_ids: list[str]) -> list[dict[str, Any]]:
        if not card_ids:
            return []
        placeholders = ",".join("?" for _ in card_ids)
        with self.cursor() as cur:
            cur.execute(
                f"""
                SELECT * FROM session_answers
                WHERE card_id IN ({placeholders})
                ORDER BY answered_at ASC
                """,
                tuple(card_ids),
            )
            return [dict(row) for row in cur.fetchall()]

    def list_ready_cards_with_decks(self, user_id: str) -> list[dict[str, Any]]:
        query = """
            SELECT c.*, d.title AS deck_title, d.user_id AS deck_user_id
            FROM cards c
            JOIN decks d ON d.id = c.deck_id
            WHERE d.status = 'ready' AND d.user_id = ?
              AND COALESCE(d.is_starter, 0) = 0
            ORDER BY d.created_at DESC, c.topic ASC, c.id ASC
        """
        with self.cursor() as cur:
            cur.execute(query, (user_id,))
            rows = [dict(r) for r in cur.fetchall()]
        cards: list[dict[str, Any]] = []
        for row in rows:
            card = self._card_out(row)
            card["deck_title"] = row.get("deck_title")
            cards.append(card)
        return cards

    def insert_events(self, user_id: str, events: list[dict[str, Any]]) -> tuple[int, int]:
        accepted = 0
        duplicates = 0
        now = iso()
        insert_sql = (
            """
            INSERT INTO events (
                id, event_id, user_id, event_name, session_id,
                properties_json, client_ts, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (event_id) DO NOTHING
            """
            if self.dialect == "postgres"
            else """
            INSERT OR IGNORE INTO events (
                id, event_id, user_id, event_name, session_id,
                properties_json, client_ts, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """
        )
        with self.cursor() as cur:
            for event in events:
                event_id = str(event["event_id"])
                cur.execute(
                    insert_sql,
                    (
                        event_id,
                        event_id,
                        user_id,
                        str(event["event_name"]),
                        event.get("session_id"),
                        json.dumps(event.get("properties") or {}),
                        event.get("client_ts"),
                        now,
                    ),
                )
                changed = cur.rowcount
                if changed > 0:
                    accepted += 1
                else:
                    duplicates += 1
        return accepted, duplicates

    def list_events(self, user_id: str) -> list[dict[str, Any]]:
        with self.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM events
                WHERE user_id = ?
                ORDER BY created_at ASC
                """,
                (user_id,),
            )
            return [dict(row) for row in cur.fetchall()]

    def get_session_by_client_id(self, user_id: str, client_session_id: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM sessions
                WHERE user_id = ? AND client_session_id = ?
                """,
                (user_id, client_session_id),
            )
            row = cur.fetchone()
        if row is None:
            return None
        data = dict(row)
        data["card_ids"] = json.loads(data["card_ids_json"])
        data["status"] = _session_status(data)
        data["mode"] = str(data.get("mode") or "deck")
        if data.get("elapsed_seconds") is None:
            data["elapsed_seconds"] = 0
        return data

    def list_sessions(
        self,
        user_id: str,
        *,
        limit: int = 20,
        offset: int = 0,
        status: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        where = "WHERE user_id = ?"
        params: list[Any] = [user_id]
        if status:
            where += " AND status = ?"
            params.append(status)
        with self.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS total FROM sessions {where}", tuple(params))
            count_row = cur.fetchone()
            total = int(_row_mapping(count_row)["total"]) if count_row is not None else 0
            cur.execute(
                f"""
                SELECT * FROM sessions
                {where}
                ORDER BY COALESCE(completed_at, started_at) DESC, started_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                tuple([*params, limit, offset]),
            )
            rows = [dict(row) for row in cur.fetchall()]
        sessions: list[dict[str, Any]] = []
        for row in rows:
            row["card_ids"] = json.loads(row["card_ids_json"])
            row["status"] = _session_status(row)
            row["mode"] = str(row.get("mode") or "deck")
            if row.get("elapsed_seconds") is None:
                row["elapsed_seconds"] = 0
            sessions.append(row)
        return sessions, total

    def get_active_session(self, user_id: str, now: datetime | None = None) -> dict[str, Any] | None:
        instant = now or utcnow()
        cutoff = instant - timedelta(hours=24)
        with self.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM sessions
                WHERE user_id = ? AND status = 'in_progress' AND completed_at IS NULL
                ORDER BY COALESCE(updated_at, started_at) DESC, started_at DESC, id DESC
                LIMIT 1
                """,
                (user_id,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        data = dict(row)
        raw_stamp = data.get("updated_at") or data.get("started_at")
        stamp = parse_utc(str(raw_stamp) if raw_stamp else None)
        if stamp is None or stamp < cutoff:
            return None
        data["card_ids"] = json.loads(data["card_ids_json"])
        data["status"] = _session_status(data)
        data["mode"] = str(data.get("mode") or "deck")
        if data.get("elapsed_seconds") is None:
            data["elapsed_seconds"] = 0
        return data

    def touch_session(
        self,
        session_id: str,
        *,
        elapsed_seconds: float | int | None = None,
        now: datetime | None = None,
    ) -> None:
        updated = iso(now)
        with self.cursor() as cur:
            if elapsed_seconds is None:
                cur.execute(
                    "UPDATE sessions SET updated_at = ? WHERE id = ?",
                    (updated, session_id),
                )
                return
            cur.execute(
                """
                UPDATE sessions
                SET elapsed_seconds = ?, updated_at = ?
                WHERE id = ?
                """,
                (elapsed_seconds, updated, session_id),
            )

    def abandon_session(self, session_id: str, now: datetime | None = None) -> None:
        updated = iso(now)
        with self.cursor() as cur:
            cur.execute(
                """
                UPDATE sessions
                SET status = 'abandoned', updated_at = ?
                WHERE id = ? AND completed_at IS NULL
                """,
                (updated, session_id),
            )

    def get_preferences(self, user_id: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            cur.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,))
            row = cur.fetchone()
        return dict(row) if row is not None else None

    def upsert_preferences(
        self,
        user_id: str,
        *,
        daily_goal_rounds: int,
        reminder_enabled: bool,
        reminder_hour: int,
        reminder_minute: int,
        timezone: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        updated = iso(now)
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT INTO user_preferences (
                    user_id, daily_goal_rounds, reminder_enabled, reminder_hour,
                    reminder_minute, timezone, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    daily_goal_rounds = excluded.daily_goal_rounds,
                    reminder_enabled = excluded.reminder_enabled,
                    reminder_hour = excluded.reminder_hour,
                    reminder_minute = excluded.reminder_minute,
                    timezone = excluded.timezone,
                    updated_at = excluded.updated_at
                """,
                (
                    user_id,
                    daily_goal_rounds,
                    1 if reminder_enabled else 0,
                    reminder_hour,
                    reminder_minute,
                    timezone,
                    updated,
                ),
            )
        stored = self.get_preferences(user_id)
        assert stored is not None
        return stored

    def get_starter_deck(self, user_id: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            cur.execute(
                DECK_SELECT
                + " WHERE d.user_id = ? AND COALESCE(d.is_starter, 0) = 1"
                + " ORDER BY d.created_at ASC LIMIT 1",
                (user_id,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return self._deck_out(dict(row))

    def insert_answer_row(
        self,
        *,
        session_id: str,
        card_id: str,
        is_correct: bool,
        answer: dict[str, Any],
        explanation: str,
        correct_answer: str,
        guessed: bool = False,
        answered_at: str | None = None,
    ) -> None:
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT INTO session_answers (
                    id, session_id, card_id, is_correct, answer_json,
                    explanation, correct_answer, answered_at, guessed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    session_id,
                    card_id,
                    1 if is_correct else 0,
                    json.dumps(answer),
                    explanation,
                    correct_answer,
                    answered_at or iso(),
                    1 if guessed else 0,
                ),
            )
