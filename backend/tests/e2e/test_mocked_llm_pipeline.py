from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from tests.conftest import wait_for_deck
from tests.e2e.helpers import STUDY_PASTE, answer_card, complete_session

LLM_CARDS: dict[str, Any] = {
    "title": "Photosynthesis Basics",
    "cards": [
        {
            "type": "mcq",
            "prompt": "What does chlorophyll absorb?",
            "options": ["Sunlight", "Soil", "Wind", "Pollen"],
            "correct_index": 0,
            "explanation": "Chlorophyll absorbs sunlight.",
            "topic": "Light Capture",
        },
        {
            "type": "fill_blank",
            "prompt": "The Calvin cycle fixes ____ into glucose.",
            "chips": ["carbon", "oxygen", "nitrogen", "helium"],
            "correct_answer": "carbon",
            "explanation": "Carbon dioxide is fixed into glucose.",
            "topic": "Calvin Cycle",
        },
        {
            "type": "concept_card",
            "title": "Stomata",
            "explanation": "Stomata are leaf pores that regulate gas exchange.",
            "rule_of_thumb": "Open stomata trade water for CO2.",
            "topic": "Gas Exchange",
        },
        {
            "type": "mcq",
            "prompt": "What travels through xylem?",
            "options": ["Water", "Pollen", "Nectar", "Spores"],
            "correct_index": 0,
            "explanation": "Xylem carries water and minerals.",
            "topic": "Transport",
        },
        {
            "type": "fill_blank",
            "prompt": "Roots absorb water and ____.",
            "chips": ["minerals", "petals", "pollen", "spores"],
            "correct_answer": "minerals",
            "explanation": "Roots take up water and minerals.",
            "topic": "Transport",
        },
        {
            "type": "concept_card",
            "title": "Photosynthesis",
            "explanation": "Photosynthesis converts light energy into chemical energy.",
            "rule_of_thumb": "Light in, sugar out.",
            "topic": "Light Capture",
        },
    ],
}


class _FakeResponse:
    def __init__(self, payload: dict[str, Any], status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "mocked llm error",
                request=httpx.Request("POST", "https://llm.test/chat/completions"),
                response=httpx.Response(self.status_code),
            )

    def json(self) -> dict[str, Any]:
        return self._payload


Handler = Callable[[str, dict[str, Any], dict[str, str]], _FakeResponse]


class _FakeClient:
    def __init__(self, handler: Handler) -> None:
        self._handler = handler

    def __enter__(self) -> _FakeClient:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def post(
        self,
        url: str,
        json: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> _FakeResponse:
        return self._handler(url, json or {}, headers or {})


def _llm_settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "llm_api_key": "test-llm-key",
            "llm_base_url": "https://llm.test/v1",
            "llm_model": "fixture-model",
        }
    )


def test_mocked_llm_generation_is_used_for_upload_and_quiz(
    settings: Settings, monkeypatch: MonkeyPatch
) -> None:
    calls: list[str] = []

    def handler(url: str, payload: dict[str, Any], headers: dict[str, str]) -> _FakeResponse:
        calls.append(url)
        assert url == "https://llm.test/v1/chat/completions"
        assert headers["Authorization"] == "Bearer test-llm-key"
        assert payload["model"] == "fixture-model"
        return _FakeResponse({"choices": [{"message": {"content": json.dumps(LLM_CARDS)}}]})

    monkeypatch.setattr(httpx, "Client", lambda *args, **kwargs: _FakeClient(handler))
    app = create_app(_llm_settings(settings))
    with TestClient(app) as client:
        guest = client.post("/v1/auth/guest")
        client.headers["Authorization"] = f"Bearer {guest.json()['access_token']}"
        uploaded = client.post("/v1/materials", data={"title": "LLM notes", "text": STUDY_PASTE})
        assert uploaded.status_code == 200, uploaded.text
        deck = wait_for_deck(client, uploaded.json()["id"])
        assert deck["status"] == "ready", deck
        assert deck["title"] == "Photosynthesis Basics"
        assert deck["card_count"] == 6
        assert calls

        session = client.post("/v1/sessions", json={"deck_id": deck["id"], "card_count": 6}).json()
        types = [card["type"] for card in session["cards"]]
        assert types.count("mcq") == 2
        assert types.count("fill_blank") == 2
        assert types.count("concept_card") == 2
        for card in session["cards"]:
            answer_card(client, session["session_id"], card, correct=True)
        summary = complete_session(client, session["session_id"])
        assert summary["correct_count"] == 6
        assert summary["missed_cards"] == []


def test_llm_http_failure_falls_back_to_local_generator(
    settings: Settings, monkeypatch: MonkeyPatch
) -> None:
    def handler(url: str, payload: dict[str, Any], headers: dict[str, str]) -> _FakeResponse:
        del url, payload, headers
        return _FakeResponse({"error": "unavailable"}, status_code=503)

    monkeypatch.setattr(httpx, "Client", lambda *args, **kwargs: _FakeClient(handler))
    app = create_app(_llm_settings(settings))
    with TestClient(app) as client:
        guest = client.post("/v1/auth/guest")
        client.headers["Authorization"] = f"Bearer {guest.json()['access_token']}"
        uploaded = client.post("/v1/materials", data={"title": "Fallback notes", "text": STUDY_PASTE})
        assert uploaded.status_code == 200, uploaded.text
        deck = wait_for_deck(client, uploaded.json()["id"])
        assert deck["status"] == "ready", deck
        assert deck["card_count"] >= 5
