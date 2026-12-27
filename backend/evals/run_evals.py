from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.generators.factory import get_generator

from evals.graders import grade_exercise_set

DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"
BACKEND_ROOT = Path(__file__).resolve().parent.parent
PRIMARY_FIXTURE = BACKEND_ROOT / "tests" / "fixtures" / "agent_evals_20kb.txt"


@dataclass
class CaseResult:
    case_id: str
    card_count: int
    schema_ok: bool
    checks: dict[str, bool]
    passed: bool
    detail: str


def _extract_section(text: str, start: str, end: str | None) -> str:
    start_at = text.find(start)
    if start_at < 0:
        raise ValueError(f"Section start not found: {start}")
    end_at = text.find(end, start_at + len(start)) if end else -1
    excerpt = text[start_at:end_at] if end_at >= 0 else text[start_at:]
    cleaned = excerpt.strip()
    if not cleaned:
        raise ValueError(f"Section '{start}' was empty")
    return cleaned


def load_dataset(path: Path = DATASET_PATH) -> list[dict[str, str]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("dataset.json must be a list")
    cases: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("dataset entries must be objects")
        case = {str(key): str(value) for key, value in item.items()}
        fixture = case.get("fixture")
        if fixture:
            fixture_path = BACKEND_ROOT / fixture
            text = fixture_path.read_text(encoding="utf-8")
            start = case.get("section_start")
            if start:
                text = _extract_section(text, start, case.get("section_end"))
            case["text"] = text
        if not case.get("text"):
            raise ValueError(f"Eval case {case.get('id')} has no text")
        cases.append(case)
    return cases


def run_evals(*, live: bool = False, settings: Settings | None = None) -> list[CaseResult]:
    resolved = settings or Settings()
    if live and not resolved.llm_enabled:
        raise SystemExit(" --live requires LLM_API_KEY")
    generator = get_generator(resolved, live=live)
    results: list[CaseResult] = []
    for case in load_dataset():
        generated = generator.generate(
            case["text"],
            case["title"],
            source_type=case.get("source_type", "txt"),
        )
        report = grade_exercise_set(generated.model_dump())
        checks = {
            "schema": report.schema_valid,
            "title": not any(issue.check == "title" for issue in report.issues),
            "topic": not any(issue.check == "topic" for issue in report.issues),
            "mcq": not any(issue.check == "mcq" for issue in report.issues),
            "fill": not any(issue.check == "fill_blank" for issue in report.issues),
            "concept": not any(issue.check == "concept_card" for issue in report.issues),
            "mix": not any(issue.check == "mix" for issue in report.issues),
            "unique": not any(issue.check == "unique" for issue in report.issues),
        }
        detail = "; ".join(issue.message for issue in report.issues) or "ok"
        results.append(
            CaseResult(
                case_id=case["id"],
                card_count=report.card_count,
                schema_ok=report.schema_valid,
                checks=checks,
                passed=report.passed,
                detail=detail,
            )
        )
    return results


def print_summary(results: list[CaseResult]) -> None:
    headers = ("CASE", "CARDS", "SCHEMA", "TITLE", "TOPIC", "MCQ", "FILL", "CONCEPT", "MIX", "UNIQUE", "RESULT")
    rows = [headers]
    for result in results:
        rows.append(
            (
                result.case_id,
                str(result.card_count),
                _flag(result.checks["schema"]),
                _flag(result.checks["title"]),
                _flag(result.checks["topic"]),
                _flag(result.checks["mcq"]),
                _flag(result.checks["fill"]),
                _flag(result.checks["concept"]),
                _flag(result.checks["mix"]),
                _flag(result.checks["unique"]),
                "PASS" if result.passed else "FAIL",
            )
        )
    widths = [max(len(row[i]) for row in rows) for i in range(len(headers))]
    for row in rows:
        print("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)))
    failed = [result for result in results if not result.passed]
    print()
    print(f"{len(results) - len(failed)}/{len(results)} passed")
    for result in failed:
        print(f"FAIL {result.case_id}: {result.detail}")


def _flag(ok: bool) -> str:
    return "PASS" if ok else "FAIL"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Grade generated micro-learning cards.")
    parser.add_argument("--live", action="store_true", help="Use the configured LLM instead of the offline fallback.")
    args = parser.parse_args(argv)
    results = run_evals(live=args.live)
    print_summary(results)
    return 0 if results and all(result.passed for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
