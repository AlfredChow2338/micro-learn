from typing import Protocol

from app.schemas import GeneratedExerciseSet


class ExerciseGenerator(Protocol):
    provider: str
    model: str
    prompt_version: str

    def generate(self, text: str, title: str, *, source_type: str = "txt") -> GeneratedExerciseSet:
        """Turn extracted study text into typed micro-exercise cards."""
