import sqlite3
from pathlib import Path

from app.config import Settings
from app.database import Database


def test_startup_migrates_legacy_cards_without_topic(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_path = data_dir / "microlearn.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE decks (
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
        CREATE TABLE cards (
            id TEXT PRIMARY KEY,
            deck_id TEXT NOT NULL,
            card_type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 50,
            due INTEGER NOT NULL DEFAULT 1,
            times_seen INTEGER NOT NULL DEFAULT 0,
            times_correct INTEGER NOT NULL DEFAULT 0,
            last_seen_at TEXT
        );
        INSERT INTO decks (
            id, title, source_filename, source_type, status, created_at
        ) VALUES ('deck-1', 'Legacy deck', 'notes.txt', 'txt', 'ready', '2026-01-01T00:00:00+00:00');
        INSERT INTO cards (id, deck_id, card_type, payload_json)
        VALUES (
            'card-1',
            'deck-1',
            'mcq',
            '{"id":"card-1","type":"mcq","prompt":"Q?","options":["A","B","C","D"],"correct_index":0,"explanation":"Because."}'
        );
        """
    )
    conn.commit()
    conn.close()

    settings = Settings(
        microlearn_data_dir=data_dir,
        llm_api_key=None,
        trace_log_path=tmp_path / "traces.jsonl",
        database_url=None,
    )
    db = Database(settings)
    card = db.get_card("card-1")
    assert card is not None
    assert card["topic"] == "General"
    assert card["payload"]["topic"] == "General"
    weaknesses = db.list_unresolved_weaknesses()
    assert weaknesses == []
    deck = db.get_deck("deck-1")
    assert deck is not None
    assert deck["user_id"] is None
