from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import Settings

_TRACE_LOCK = threading.Lock()

TRACE_FIELDS = (
    "timestamp",
    "prompt_version",
    "provider",
    "model",
    "source_type",
    "input_chars",
    "latency_ms",
    "card_count",
    "schema_valid",
    "error",
)


def utc_timestamp() -> str:
    return datetime.now(UTC).isoformat()


def write_generation_trace(settings: Settings, record: dict[str, Any]) -> Path:
    path = settings.trace_log_path
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {field: record.get(field) for field in TRACE_FIELDS}
    line = json.dumps(payload, ensure_ascii=True)
    with _TRACE_LOCK, path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    return path


def read_generation_traces(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            loaded = json.loads(line)
            if not isinstance(loaded, dict):
                raise ValueError("Trace line is not a JSON object")
            records.append(loaded)
    return records
