from __future__ import annotations

import unittest

from brain.retrieval import score_notes, tokenize


class RetrievalTests(unittest.TestCase):
    def test_title_matches_rank_above_body_only_matches(self) -> None:
        records = [
            {"id": 0, "label": "Operations", "text": "retainer tiers"},
            {"id": 1, "label": "Retainer Tiers", "text": "pricing policies"},
        ]

        self.assertEqual(score_notes("retainer tiers", records)[0]["id"], 1)

    def test_document_length_normalization_reduces_unrelated_long_note_bias(self) -> None:
        records = [
            {"id": 0, "label": "Short", "text": "renewal forecast"},
            {"id": 1, "label": "Long", "text": "renewal forecast " + "unrelated " * 300},
        ]

        self.assertEqual(score_notes("renewal forecast", records)[0]["id"], 0)

    def test_ties_are_stable_by_note_id(self) -> None:
        records = [
            {"id": 9, "label": "One", "text": "alpha beta"},
            {"id": 2, "label": "Two", "text": "alpha beta"},
        ]

        self.assertEqual([record["id"] for record in score_notes("alpha", records)], [2, 9])

    def test_stopword_only_query_and_nonpositive_top_k_return_no_notes(self) -> None:
        records = [{"id": 0, "label": "Retainer", "text": "pricing"}]

        self.assertEqual(score_notes("what is the", records), [])
        self.assertEqual(score_notes("retainer", records, top_k=0), [])

    def test_tokenize_still_excludes_stopwords(self) -> None:
        self.assertEqual(tokenize("What are the pricing tiers?"), ["pricing", "tiers"])

    def test_invalid_title_weight_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "title_weight"):
            score_notes("alpha", [{"id": 0, "label": "alpha", "text": ""}], title_weight=-1)


if __name__ == "__main__":
    unittest.main()
