from pathlib import Path

from app.config import Settings
from app.generators.factory import get_generator
from app.tracing import TRACE_FIELDS, read_generation_traces
from evals.graders import grade_exercise_set
from evals.run_evals import PRIMARY_FIXTURE, load_dataset, run_evals


def test_trace_logger_writes_required_fields(tmp_path: Path) -> None:
    settings = Settings(
        microlearn_data_dir=tmp_path / "data",
        llm_api_key=None,
        trace_log_path=tmp_path / "traces" / "generation_traces.jsonl",
    )
    generator = get_generator(settings, live=False)
    generated = generator.generate(
        "Cache-aside loads the database on a miss and then stores the row in Redis.",
        "Cache-aside",
        source_type="txt",
    )
    traces = read_generation_traces(settings.trace_log_path)
    assert len(traces) == 1
    record = traces[0]
    for field in TRACE_FIELDS:
        assert field in record
    assert record["provider"] == "fallback"
    assert record["model"] == "local-fallback"
    assert record["source_type"] == "txt"
    assert record["schema_valid"] is True
    assert record["card_count"] == len(generated.cards)
    assert record["error"] is None
    assert record["input_chars"] > 0
    assert record["latency_ms"] >= 0


def test_graders_accept_valid_set_and_reject_broken_cards() -> None:
    valid = {
        "title": "Photosynthesis In Plants",
        "cards": [
            {
                "type": "mcq",
                "prompt": "Which structure absorbs sunlight?",
                "options": ["Chlorophyll", "Xylem", "Stomata", "Glucose"],
                "correct_index": 0,
                "explanation": "Chlorophyll absorbs light.",
                "topic": "Light Absorption",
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
                "topic": "Gas Exchange",
            },
            {
                "type": "fill_blank",
                "prompt": "Roots absorb water and ____.",
                "chips": ["minerals", "petals", "pollen", "spores"],
                "correct_answer": "minerals",
                "explanation": "Roots take up water and minerals.",
                "topic": "Calvin Cycle",
            },
        ]
    }
    report = grade_exercise_set(valid)
    assert report.passed, report.issues

    broken = {
        "cards": [
            {
                "type": "mcq",
                "prompt": "x" * 200,
                "options": ["A", "A", "", "D"],
                "correct_index": 9,
                "explanation": "",
            }
        ]
    }
    failed = grade_exercise_set(broken)
    assert failed.schema_valid is False or not failed.passed


def test_offline_eval_runner_passes_golden_dataset(tmp_path: Path) -> None:
    settings = Settings(
        microlearn_data_dir=tmp_path / "data",
        llm_api_key=None,
        trace_log_path=tmp_path / "traces" / "generation_traces.jsonl",
    )
    dataset = load_dataset()
    assert dataset[0]["id"] == "agent-evals-20kb"
    assert dataset[0]["text"] == PRIMARY_FIXTURE.read_text(encoding="utf-8")
    assert PRIMARY_FIXTURE.stat().st_size < 20 * 1024
    assert any(case["id"] == "agent-evals-preface" for case in dataset)
    results = run_evals(live=False, settings=settings)
    assert results
    assert all(result.passed for result in results), [result.detail for result in results if not result.passed]
    traces = read_generation_traces(settings.trace_log_path)
    assert len(traces) == len(results)
