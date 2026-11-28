"""Offline, deterministic summaries of explicitly submitted answer ratings."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any

FEEDBACK_ID_RE = re.compile(r"^[a-f0-9]{32}$")
MODEL_RE = re.compile(r"^[A-Za-z0-9._:/+-]{1,128}$")
ALLOWED_MODES = {"legacy", "parallel_agents", "abstained"}
ALLOWED_RATINGS = {"helpful", "not_helpful"}
EXPECTED_FIELDS = {"feedback_id", "created_at", "model", "mode", "source_count", "rating"}
MAX_LOG_BYTES = 2 * 1024 * 1024


def load_feedback(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    if path.stat().st_size > MAX_LOG_BYTES:
        raise ValueError("Feedback log exceeds the supported size limit")

    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8") as log_file:
        for line_number, line in enumerate(log_file, start=1):
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on feedback log line {line_number}") from exc
            if not isinstance(record, dict):
                raise ValueError(f"Invalid feedback record on line {line_number}")
            if set(record) != EXPECTED_FIELDS:
                raise ValueError(f"Unexpected feedback fields on line {line_number}")
            feedback_id = record.get("feedback_id")
            if not isinstance(feedback_id, str) or not FEEDBACK_ID_RE.fullmatch(feedback_id):
                raise ValueError(f"Invalid feedback ID on line {line_number}")
            if feedback_id in seen_ids:
                raise ValueError(f"Duplicate feedback ID on line {line_number}")
            if record.get("rating") not in ALLOWED_RATINGS:
                raise ValueError(f"Invalid rating on feedback log line {line_number}")
            if record.get("mode") not in ALLOWED_MODES:
                raise ValueError(f"Invalid mode on feedback log line {line_number}")
            model = record.get("model")
            source_count = record.get("source_count")
            created_at = record.get("created_at")
            if not isinstance(model, str) or not MODEL_RE.fullmatch(model):
                raise ValueError(f"Invalid model on feedback log line {line_number}")
            if isinstance(source_count, bool) or not isinstance(source_count, int) or not 0 <= source_count <= 6:
                raise ValueError(f"Invalid source count on feedback log line {line_number}")
            if not isinstance(created_at, str):
                raise ValueError(f"Invalid timestamp on feedback log line {line_number}")
            try:
                timestamp = datetime.fromisoformat(created_at)
            except ValueError as exc:
                raise ValueError(f"Invalid timestamp on feedback log line {line_number}") from exc
            if timestamp.tzinfo is None:
                raise ValueError(f"Invalid timestamp on feedback log line {line_number}")
            seen_ids.add(feedback_id)
            records.append(record)
    return records


def _metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    counts = Counter(record["rating"] for record in records)
    total = len(records)
    return {
        "responses": total,
        "helpful": counts["helpful"],
        "not_helpful": counts["not_helpful"],
        "helpful_rate": round(counts["helpful"] / total, 4) if total else None,
    }


def summarize_feedback(records: list[dict[str, Any]]) -> dict[str, Any]:
    by_model: dict[str, list[dict[str, Any]]] = {}
    by_mode: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        by_model.setdefault(record["model"], []).append(record)
        by_mode.setdefault(record["mode"], []).append(record)
    return {
        "total": _metrics(records),
        "by_model": {name: _metrics(group) for name, group in sorted(by_model.items())},
        "by_mode": {name: _metrics(group) for name, group in sorted(by_mode.items())},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Summarize local JARVIS answer feedback without model calls.")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "logs" / "feedback.jsonl",
        help="feedback JSONL file (default: project logs/feedback.jsonl)",
    )
    args = parser.parse_args()
    try:
        result = summarize_feedback(load_feedback(args.input))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
