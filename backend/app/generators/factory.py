from app.config import Settings
from app.generators.fallback import FallbackExerciseGenerator
from app.generators.llm import LLMExerciseGenerator
from app.generators.protocol import ExerciseGenerator
from app.generators.traced import TracedExerciseGenerator


def get_generator(settings: Settings, *, live: bool | None = None) -> ExerciseGenerator:
    use_llm = settings.llm_enabled if live is None else live
    inner: ExerciseGenerator
    if use_llm:
        if not settings.llm_enabled:
            raise RuntimeError("Live generation requires LLM_API_KEY")
        inner = LLMExerciseGenerator(settings)
    else:
        inner = FallbackExerciseGenerator()
    return TracedExerciseGenerator(inner, settings)
