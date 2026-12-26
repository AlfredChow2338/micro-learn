from app.config import Settings
from app.generators.fallback import FallbackExerciseGenerator
from app.generators.llm import LLMExerciseGenerator
from app.generators.protocol import ExerciseGenerator


def get_generator(settings: Settings) -> ExerciseGenerator:
    if settings.llm_enabled:
        return LLMExerciseGenerator(settings)
    return FallbackExerciseGenerator()
