from __future__ import annotations

import json

import httpx

from app.config import Settings
from app.generators.fallback import FallbackExerciseGenerator
from app.schemas import GeneratedExerciseSet

SYSTEM_PROMPT = """You write 60-second micro-revision exercises from study notes.
Rules:
- Short stems only. No trivia padding.
- Mix three types: mcq, fill_blank, concept_card.
- mcq: exactly 4 options, one clearly correct, short explanation.
- fill_blank: prompt contains ____ once; exactly 4 word chips including the answer.
- concept_card: title, explanation of at most 60 words, and a one-line rule_of_thumb.
- Produce 6 to 8 cards covering the source material.
- Return JSON only matching the schema.
"""


class LLMExerciseGenerator:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._fallback = FallbackExerciseGenerator()

    def generate(self, text: str, title: str) -> GeneratedExerciseSet:
        try:
            return self._generate_remote(text, title)
        except Exception:
            return self._fallback.generate(text, title)

    def _generate_remote(self, text: str, title: str) -> GeneratedExerciseSet:
        schema = GeneratedExerciseSet.model_json_schema()
        payload = {
            "model": self.settings.llm_model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"Deck title: {title}\n\n"
                        f"Study material:\n{text[:12000]}\n\n"
                        f"JSON schema:\n{json.dumps(schema)}"
                    ),
                },
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        url = self.settings.llm_base_url.rstrip("/") + "/chat/completions"
        with httpx.Client(timeout=60.0) as client:
            response = client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        result = GeneratedExerciseSet.model_validate(parsed)
        if len(result.cards) < 5:
            raise ValueError("LLM returned too few cards")
        return result
