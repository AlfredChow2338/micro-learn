from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.config import Settings

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS decks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    source_filename TEXT NOT NULL,
    source_type TEXT NOT NULL,
    status TEXT NOT NULL,
    error_message TEXT,
    stored_path TEXT,
    extracted_text TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cards (
    id TEXT PRIMARY KEY,
    deck_id TEXT NOT NULL,
    card_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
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
    retry_of_session_id TEXT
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

CREATE INDEX IF NOT EXISTS idx_cards_deck ON cards(deck_id);
CREATE INDEX IF NOT EXISTS idx_cards_due ON cards(due, priority);
CREATE INDEX IF NOT EXISTS idx_answers_session ON session_answers(session_id);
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


class Database:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.path = settings.db_path
        self.settings.microlearn_data_dir.mkdir(parents=True, exist_ok=True)
        self.settings.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            conn.commit()

    @contextmanager
    def cursor(self) -> Iterator[sqlite3.Cursor]:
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

    def create_deck(
        self,
        *,
        title: str,
        source_filename: str,
        source_type: str,
        stored_path: str | None,
    ) -> dict[str, Any]:
        deck_id = new_id()
        created_at = iso()
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT INTO decks (
                    id, title, source_filename, source_type, status,
                    error_message, stored_path, extracted_text, created_at
                ) VALUES (?, ?, ?, ?, 'processing', NULL, ?, NULL, ?)
                """,
                (deck_id, title, source_filename, source_type, stored_path, created_at),
            )
        deck = self.get_deck(deck_id)
        assert deck is not None
        return deck

    def get_deck(self, deck_id: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            cur.execute(DECK_SELECT + " WHERE d.id = ?", (deck_id,))
            row = cur.fetchone()
        if row is None:
            return None
        return self._deck_out(dict(row))

    def list_decks(self) -> list[dict[str, Any]]:
        with self.cursor() as cur:
            cur.execute(DECK_SELECT + " ORDER BY d.created_at DESC")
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
        }

    def mark_deck_ready(self, deck_id: str, extracted_text: str) -> None:
        with self.cursor() as cur:
            cur.execute(
                """
                UPDATE decks
                SET status = 'ready', extracted_text = ?, error_message = NULL
                WHERE id = ?
                """,
                (extracted_text, deck_id),
            )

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
                cur.execute(
                    """
                    INSERT INTO cards (
                        id, deck_id, card_type, payload_json, priority, due
                    ) VALUES (?, ?, ?, ?, 50, 1)
                    """,
                    (card_id, deck_id, stored["type"], json.dumps(stored)),
                )

    def get_card(self, card_id: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            cur.execute("SELECT * FROM cards WHERE id = ?", (card_id,))
            row = cur.fetchone()
        if row is None:
            return None
        data = dict(row)
        data["payload"] = json.loads(data["payload_json"])
        return data

    def list_ready_cards(self, deck_id: str | None = None) -> list[dict[str, Any]]:
        query = """
            SELECT c.* FROM cards c
            JOIN decks d ON d.id = c.deck_id
            WHERE d.status = 'ready'
        """
        params: tuple[Any, ...] = ()
        if deck_id:
            query += " AND c.deck_id = ?"
            params = (deck_id,)
        query += " ORDER BY c.due DESC, c.priority DESC, COALESCE(c.last_seen_at, '') ASC"
        with self.cursor() as cur:
            cur.execute(query, params)
            rows = [dict(r) for r in cur.fetchall()]
        for row in rows:
            row["payload"] = json.loads(row["payload_json"])
        return rows

    def create_session(
        self,
        *,
        deck_id: str | None,
        deck_title: str,
        card_ids: list[str],
        retry_of_session_id: str | None = None,
    ) -> dict[str, Any]:
        session_id = new_id()
        started_at = iso()
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT INTO sessions (
                    id, deck_id, deck_title, card_ids_json, started_at, retry_of_session_id
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    deck_id,
                    deck_title,
                    json.dumps(card_ids),
                    started_at,
                    retry_of_session_id,
                ),
            )
        session = self.get_session(session_id)
        assert session is not None
        return session

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            cur.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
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
    ) -> None:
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
                    iso(),
                ),
            )
            if is_correct:
                cur.execute(
                    """
                    UPDATE cards
                    SET due = 0,
                        priority = MAX(0, priority - 20),
                        times_seen = times_seen + 1,
                        times_correct = times_correct + 1,
                        last_seen_at = ?
                    WHERE id = ?
                    """,
                    (iso(), card_id),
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
                    (iso(), card_id),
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
