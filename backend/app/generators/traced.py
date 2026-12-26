from __future__ import annotations

import time

from app.config import Settings
from app.generators.protocol import ExerciseGenerator
from app.schemas import GeneratedExerciseSet
from app.tracing import utc_timestamp, write_generation_trace


class TracedExerciseGenerator:
    def __init__(self, inner: ExerciseGenerator, settings: Settings) -> None:
        self.inner = inner
        self.settings = settings
        self.provider = inner.provider
        self.model = inner.model
        self.prompt_version = inner.prompt_version

    def generate(self, text: str, title: str, *, source_type: str = "txt") -> GeneratedExerciseSet:
        started = time.perf_counter()
        error: str | None = None
        schema_valid = False
        card_count = 0
        provider = self.inner.provider
        model = self.inner.model
        prompt_version = self.inner.prompt_version
        try:
            result = self.inner.generate(text, title, source_type=source_type)
            validated = GeneratedExerciseSet.model_validate(result.model_dump())
            schema_valid = True
            card_count = len(validated.cards)
            provider = getattr(self.inner, "last_provider", provider)
            model = getattr(self.inner, "last_model", model)
            prompt_version = getattr(self.inner, "last_prompt_version", prompt_version)
            return validated
        except Exception as exc:
            error = str(exc)
            raise
        finally:
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            write_generation_trace(
                self.settings,
                {
                    "timestamp": utc_timestamp(),
                    "prompt_version": prompt_version,
                    "provider": provider,
                    "model": model,
                    "source_type": source_type,
                    "input_chars": len(text),
                    "latency_ms": latency_ms,
                    "card_count": card_count,
                    "schema_valid": schema_valid,
                    "error": error,
                },
            )
