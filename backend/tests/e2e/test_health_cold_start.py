from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def test_health_is_public_and_ready_on_cold_start(anon_client: TestClient) -> None:
    health = anon_client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    openapi = anon_client.get("/openapi.json")
    assert openapi.status_code == 200
    assert "/health" in openapi.json()["paths"]


def test_cold_start_creates_empty_user_scoped_state(anon_client: TestClient) -> None:
    guest = anon_client.post("/v1/auth/guest")
    assert guest.status_code == 200, guest.text
    token = guest.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = anon_client.get("/v1/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    assert me.json()["user"]["provider"] == "guest"

    decks = anon_client.get("/v1/decks", headers=headers)
    assert decks.status_code == 200, decks.text
    assert decks.json()["decks"] == []

    weaknesses = anon_client.get("/v1/weaknesses", headers=headers)
    assert weaknesses.status_code == 200, weaknesses.text
    assert weaknesses.json()["total_count"] == 0
    assert weaknesses.json()["weaknesses"] == []

    stats = anon_client.get("/v1/stats", headers=headers)
    assert stats.status_code == 200, stats.text
    assert stats.json() == {
        "current_streak": 0,
        "completed_today": 0,
        "daily_goal": 1,
        "daily_goal_met": False,
        "due_count": 0,
    }


def test_fresh_process_can_serve_health_without_prior_requests(settings: Settings) -> None:
    app = create_app(settings)
    with TestClient(app) as client:
        first = client.get("/health")
        second = client.get("/health")
        assert first.status_code == 200
        assert second.json() == {"status": "ok"}
        guest = client.post("/v1/auth/guest")
        assert guest.status_code == 200, guest.text
