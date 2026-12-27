from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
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
    user_id TEXT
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
    user_id TEXT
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

CREATE INDEX IF NOT EXISTS idx_cards_deck ON cards(deck_id);
CREATE INDEX IF NOT EXISTS idx_cards_due ON cards(due, priority);
CREATE INDEX IF NOT EXISTS idx_answers_session ON session_answers(session_id);
CREATE INDEX IF NOT EXISTS idx_events_user ON events(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_sessions_user_completed ON sessions(user_id, completed_at);
"""

DECK_SELECT = """
SELECT
    d.*,
    (SELECT COUNT(*) FROM cards c WHERE c.deck_id = d.id) AS card_count,
    (SELECT COUNT(*) FROM cards c WHERE c.deck_id = d.id AND c.due = 1) AS due_count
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
    ) -> dict[str, Any]:
        deck_id = new_id()
        created_at = iso()
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT INTO decks (
                    id, title, source_filename, source_type, status,
                    error_message, stored_path, extracted_text, created_at, user_id
                ) VALUES (?, ?, ?, ?, 'processing', NULL, ?, NULL, ?, ?)
                """,
                (deck_id, title, source_filename, source_type, stored_path, created_at, user_id),
            )
        deck = self.get_deck(deck_id)
        assert deck is not None
        return deck

    def get_deck(self, deck_id: str, user_id: str | None = None) -> dict[str, Any] | None:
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
        return self._deck_out(dict(row))

    def list_decks(self, user_id: str) -> list[dict[str, Any]]:
        with self.cursor() as cur:
            cur.execute(DECK_SELECT + " WHERE d.user_id = ? ORDER BY d.created_at DESC", (user_id,))
            rows = [dict(r) for r in cur.fetchall()]
        return [self._deck_out(row) for row in rows]

    def _deck_out(self, row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "source_filename": row["source_filename"],
            "source_type": row["source_type"],
            "status": row["status"],
            "card_count": int(row["card_count"]),
            "due_count": int(row["due_count"]),
            "created_at": row["created_at"],
            "error_message": row["error_message"],
            "stored_path": row["stored_path"],
            "extracted_text": row["extracted_text"],
            "user_id": row.get("user_id"),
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
    ) -> dict[str, Any]:
        session_id = new_id()
        started_at = iso()
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT INTO sessions (
                    id, deck_id, deck_title, card_ids_json, started_at, retry_of_session_id, user_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    deck_id,
                    deck_title,
                    json.dumps(card_ids),
                    started_at,
                    retry_of_session_id,
                    user_id,
                ),
            )
        session = self.get_session(session_id)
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
    ) -> None:
        now = iso()
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT INTO session_answers (
                    id, session_id, card_id, is_correct, answer_json,
                    explanation, correct_answer, answered_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    session_id,
                    card_id,
                    1 if is_correct else 0,
                    json.dumps(answer),
                    explanation,
                    correct_answer,
                    now,
                ),
            )
            if is_correct:
                cur.execute(
                    """
                    UPDATE cards
                    SET due = 0,
                        priority = CASE WHEN priority - 20 < 0 THEN 0 ELSE priority - 20 END,
                        times_seen = times_seen + 1,
                        times_correct = times_correct + 1,
                        last_seen_at = ?
                    WHERE id = ?
                    """,
                    (now, card_id),
                )
                cur.execute(
                    """
                    UPDATE weaknesses
                    SET resolved = 1, resolved_at = ?
                    WHERE card_id = ? AND resolved = 0
                    """,
                    (now, card_id),
                )
            else:
                cur.execute(
                    """
                    UPDATE cards
                    SET due = 1,
                        priority = priority + 30,
                        times_seen = times_seen + 1,
                        last_seen_at = ?
                    WHERE id = ?
                    """,
                    (now, card_id),
                )
                cur.execute(
                    """
                    INSERT INTO weaknesses (
                        card_id, deck_id, miss_count, last_wrong_answer,
                        last_missed_at, resolved, resolved_at, user_id
                    ) VALUES (?, ?, 1, ?, ?, 0, NULL, ?)
                    ON CONFLICT(card_id) DO UPDATE SET
                        miss_count = miss_count + 1,
                        last_wrong_answer = excluded.last_wrong_answer,
                        last_missed_at = excluded.last_missed_at,
                        resolved = 0,
                        resolved_at = NULL,
                        deck_id = excluded.deck_id,
                        user_id = excluded.user_id
                    """,
                    (card_id, deck_id, your_answer, now, user_id),
                )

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

    def complete_session(self, session_id: str, elapsed_seconds: float) -> None:
        with self.cursor() as cur:
            cur.execute(
                """
                UPDATE sessions
                SET completed_at = ?, elapsed_seconds = ?
                WHERE id = ?
                """,
                (iso(), elapsed_seconds, session_id),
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

    def count_due_cards(self, user_id: str) -> int:
        with self.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS due_count
                FROM cards c
                JOIN decks d ON d.id = c.deck_id
                WHERE d.user_id = ? AND d.status = 'ready' AND c.due = 1
                """,
                (user_id,),
            )
            row = cur.fetchone()
        if row is None:
            return 0
        return int(_row_mapping(row)["due_count"])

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
