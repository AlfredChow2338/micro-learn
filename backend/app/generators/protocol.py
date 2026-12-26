from typing import Protocol

from app.schemas import GeneratedExerciseSet


class ExerciseGenerator(Protocol):
    def generate(self, text: str, title: str) -> GeneratedExerciseSet:
        """Turn extracted study text into typed micro-exercise cards."""
