from __future__ import annotations

import json
from pathlib import Path
import unittest

from core.retrieval_evaluation import evaluate_retrieval, validate_dataset

FIXTURE = Path(__file__).parent / "fixtures" / "retrieval_benchmark.json"


class RetrievalEvaluationTests(unittest.TestCase):
    def test_bundled_benchmark_reports_retrieval_and_abstention_metrics(self) -> None:
        dataset = json.loads(FIXTURE.read_text(encoding="utf-8"))
        notes, cases = validate_dataset(dataset)

        result = evaluate_retrieval(notes, cases)

        self.assertEqual(result["queries"], 6)
        self.assertEqual(result["recall_at_k"], 1.0)
        self.assertEqual(result["mean_reciprocal_rank"], 1.0)
        self.assertEqual(result["abstention_accuracy"], 1.0)
        self.assertIsNone(result["results"][-1]["first_relevant_rank"])
        self.assertTrue(result["results"][-1]["correct_abstention"])

    def test_rank_and_top_k_metrics_detect_a_missed_first_choice(self) -> None:
        notes = [
            {"id": 0, "label": "Other note", "text": "shared token"},
            {"id": 1, "label": "Target note", "text": "shared token garden"},
        ]
        cases = [{"query": "shared", "relevant_note_ids": [1]}]

        top_one = evaluate_retrieval(notes, cases, top_k=1)
        top_two = evaluate_retrieval(notes, cases, top_k=2)

        self.assertEqual(top_one["recall_at_k"], 0.0)
        self.assertEqual(top_two["recall_at_k"], 1.0)
        self.assertEqual(top_two["mean_reciprocal_rank"], 0.5)

    def test_dataset_validation_rejects_unknown_and_duplicate_ids(self) -> None:
        dataset = json.loads(FIXTURE.read_text(encoding="utf-8"))
        dataset["cases"][0]["relevant_note_ids"] = [999]
        with self.assertRaisesRegex(ValueError, "refer to records"):
            validate_dataset(dataset)

        dataset = json.loads(FIXTURE.read_text(encoding="utf-8"))
        dataset["notes"].append(dict(dataset["notes"][0]))
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_dataset(dataset)

    def test_invalid_top_k_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "top_k"):
            evaluate_retrieval([], [{"query": "q", "relevant_note_ids": []}], top_k=0)


if __name__ == "__main__":
    unittest.main()
