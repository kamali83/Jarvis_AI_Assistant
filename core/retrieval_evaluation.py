"""Offline benchmark for source retrieval; it does not call a language model."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from brain.retrieval import score_notes

MAX_NOTES = 1000
MAX_CASES = 500
MAX_TEXT_LENGTH = 12000
MAX_QUERY_LENGTH = 1000
MAX_DATASET_BYTES = 20 * 1024 * 1024


def validate_dataset(dataset: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(dataset, dict) or set(dataset) != {"version", "notes", "cases"}:
        raise ValueError("Dataset must contain exactly version, notes, and cases")
    if dataset["version"] != 1:
        raise ValueError("Unsupported benchmark dataset version")
    notes = dataset["notes"]
    cases = dataset["cases"]
    if not isinstance(notes, list) or not 1 <= len(notes) <= MAX_NOTES:
        raise ValueError("Dataset notes must contain 1 to 1000 records")
    if not isinstance(cases, list) or not 1 <= len(cases) <= MAX_CASES:
        raise ValueError("Dataset cases must contain 1 to 500 queries")

    note_ids: set[int] = set()
    for note in notes:
        if not isinstance(note, dict) or set(note) != {"id", "label", "text"}:
            raise ValueError("Each note must contain exactly id, label, and text")
        note_id = note["id"]
        if isinstance(note_id, bool) or not isinstance(note_id, int) or not 0 <= note_id <= 2**31 - 1:
            raise ValueError("Note IDs must be non-negative 32-bit integers")
        if note_id in note_ids:
            raise ValueError("Note IDs must be unique")
        for field in ("label", "text"):
            value = note[field]
            if not isinstance(value, str) or len(value) > MAX_TEXT_LENGTH:
                raise ValueError(f"Note {field} must be text no longer than {MAX_TEXT_LENGTH} characters")
        note_ids.add(note_id)

    for case in cases:
        if not isinstance(case, dict) or set(case) != {"query", "relevant_note_ids"}:
            raise ValueError("Each case must contain exactly query and relevant_note_ids")
        query = case["query"]
        relevant_ids = case["relevant_note_ids"]
        if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_LENGTH:
            raise ValueError("Queries must be non-empty text within the supported length")
        if not isinstance(relevant_ids, list) or any(
            isinstance(note_id, bool) or not isinstance(note_id, int) or note_id not in note_ids
            for note_id in relevant_ids
        ):
            raise ValueError("Relevant note IDs must refer to records in the dataset")
        if len(set(relevant_ids)) != len(relevant_ids):
            raise ValueError("Relevant note IDs must be unique within each case")
    return notes, cases


def evaluate_retrieval(notes: list[dict[str, Any]], cases: list[dict[str, Any]], top_k: int = 3) -> dict[str, Any]:
    if isinstance(top_k, bool) or not isinstance(top_k, int) or not 1 <= top_k <= 20:
        raise ValueError("top_k must be an integer from 1 to 20")

    relevant_case_count = 0
    retrieval_hits = 0
    reciprocal_rank_sum = 0.0
    abstention_case_count = 0
    correct_abstentions = 0
    results: list[dict[str, Any]] = []

    for case in cases:
        expected = case["relevant_note_ids"]
        retrieved = score_notes(case["query"], notes, top_k=top_k)
        retrieved_ids = [int(note["id"]) for note in retrieved]
        rank = next((index for index, note_id in enumerate(retrieved_ids, start=1) if note_id in expected), None)
        correct_abstention: bool | None = None
        if expected:
            relevant_case_count += 1
            if rank is not None:
                retrieval_hits += 1
                reciprocal_rank_sum += 1.0 / rank
        else:
            abstention_case_count += 1
            correct_abstention = not retrieved_ids
            correct_abstentions += int(correct_abstention)
        results.append({
            "query": case["query"],
            "expected_relevant_ids": expected,
            "retrieved_ids": retrieved_ids,
            "first_relevant_rank": rank,
            "correct_abstention": correct_abstention,
        })

    return {
        "top_k": top_k,
        "queries": len(cases),
        "relevant_queries": relevant_case_count,
        "recall_at_k": round(retrieval_hits / relevant_case_count, 4) if relevant_case_count else None,
        "mean_reciprocal_rank": round(reciprocal_rank_sum / relevant_case_count, 4) if relevant_case_count else None,
        "abstention_queries": abstention_case_count,
        "correct_abstentions": correct_abstentions,
        "abstention_accuracy": round(correct_abstentions / abstention_case_count, 4) if abstention_case_count else None,
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run JARVIS source-retrieval benchmark offline.")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "retrieval_benchmark.json",
        help="JSON benchmark dataset (default: bundled synthetic fixture)",
    )
    parser.add_argument("--top-k", type=int, default=3, help="number of ranked sources to evaluate (1-20)")
    args = parser.parse_args()
    try:
        if args.dataset.stat().st_size > MAX_DATASET_BYTES:
            raise ValueError("Dataset exceeds the supported 20 MiB size limit")
        dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
        notes, cases = validate_dataset(dataset)
        result = evaluate_retrieval(notes, cases, top_k=args.top_k)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
