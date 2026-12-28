from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from app.config import Settings
from app.main import create_app
from app.rate_limit import reset_rate_limiter
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

pytest_plugins = ["tests.e2e.postgres_support"]


@pytest.fixture(autouse=True)
def _disable_rate_limits_for_existing_suites(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    reset_rate_limiter()
    yield
    reset_rate_limiter()

STUDY_TEXT = """Photosynthesis converts light energy into chemical energy in plants.
Chlorophyll absorbs sunlight mainly in the blue and red wavelengths.
The Calvin cycle uses ATP and NADPH to fix carbon dioxide into glucose.
Stomata are pores that regulate gas exchange on the leaf surface.
Roots absorb water and minerals that travel through xylem tissue.
"""


def build_simple_pdf(text: str) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    lines = [line for line in escaped.splitlines() if line.strip()] or [escaped]
    commands = ["BT /F1 12 Tf 50 740 Td"]
    for index, line in enumerate(lines):
        if index:
            commands.append("0 -16 Td")
        commands.append(f"({line}) Tj")
    commands.append("ET")
    stream = "\n".join(commands).encode("latin-1", errors="replace")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        b"4 0 obj << /Length %d >> stream\n" % len(stream) + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_start = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_start}\n%%EOF\n".encode()
    )
    return bytes(pdf)


def build_sample_png(path: Path, text: str) -> None:
    image = Image.new("RGB", (1400, 360), "white")
    draw = ImageDraw.Draw(image)
    font_path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    font = ImageFont.truetype(str(font_path), 36) if font_path.exists() else ImageFont.load_default()
    y = 24
    for line in text.strip().splitlines():
        draw.text((24, y), line, fill="black", font=font)
        y += 52
    image.save(path, format="PNG")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        microlearn_data_dir=tmp_path / "data",
        llm_api_key=None,
        trace_log_path=tmp_path / "traces" / "generation_traces.jsonl",
        auth_jwt_secret="test-auth-jwt-secret-32bytes-min",
        database_url=None,
    )


@pytest.fixture
def anon_client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def client(anon_client: TestClient) -> TestClient:
    response = anon_client.post("/v1/auth/guest")
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    anon_client.headers["Authorization"] = f"Bearer {token}"
    return anon_client


@pytest.fixture
def sample_txt(tmp_path: Path) -> Path:
    path = tmp_path / "photosynthesis.txt"
    path.write_text(STUDY_TEXT, encoding="utf-8")
    return path


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    path = tmp_path / "photosynthesis.pdf"
    path.write_bytes(build_simple_pdf(STUDY_TEXT))
    return path


@pytest.fixture
def sample_png(tmp_path: Path) -> Path:
    path = tmp_path / "photosynthesis.png"
    build_sample_png(path, STUDY_TEXT)
    return path


def wait_for_deck(client: TestClient, deck_id: str, timeout_loops: int = 20) -> dict[str, Any]:
    for _ in range(timeout_loops):
        decks = client.get("/v1/decks").json()["decks"]
        match = next(deck for deck in decks if deck["id"] == deck_id)
        if match["status"] in {"ready", "failed"}:
            return dict(match)
    raise AssertionError(f"Deck {deck_id} did not finish processing")


def upload_txt(client: TestClient, sample_txt: Path, title: str = "Photosynthesis") -> dict[str, Any]:
    with sample_txt.open("rb") as handle:
        response = client.post(
            "/v1/materials",
            files={"file": ("photosynthesis.txt", handle, "text/plain")},
            data={"title": title},
        )
    assert response.status_code == 200, response.text
    deck = wait_for_deck(client, response.json()["id"])
    assert deck["status"] == "ready", deck
    return deck


def card_payload(client: TestClient, card_id: str) -> dict[str, Any]:
    db = client.app.state.db  # type: ignore[attr-defined]
    card = db.get_card(card_id)
    assert card is not None
    payload = card["payload"]
    assert isinstance(payload, dict)
    return payload
