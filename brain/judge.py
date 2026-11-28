"""Honesty Judge (Phase 2.4): blocks fabricated action claims with no tool receipt."""

from __future__ import annotations

import re
import time
from typing import Any

from reflex.gates import BACKED, CLAIM, JUDGE_BUDGET_S

ACTION_CLAIM_RE = re.compile(
    r"\b("
    r"i(?:'ve| have)?\s+(?:sent|emailed|booked|scheduled|paid|transferred|deleted|removed|called|messaged|created|filed)|"
    r"done,?\s+(?:sent|booked|emailed|scheduled|paid)|"
    r"email\s+(?:has\s+been\s+)?sent|"
    r"meeting\s+(?:is\s+)?booked|"
    r"payment\s+(?:is\s+)?(?:sent|complete|processed)"
    r")\b",
    re.IGNORECASE,
)


def evaluate_honesty(
    draft_answer: str,
    receipts: list[dict[str, Any]] | None = None,
    budget_s: float = JUDGE_BUDGET_S,
) -> dict[str, Any]:
    """Verify action claims against real tool receipts within budget_s (0.8s).

    - Never touches receipt-carrying answers.
    - Returns unchanged on timeout.
    - Blocks fabricated action claims and supplies an honest correction.
    """
    t0 = time.perf_counter()
    receipt_list = receipts or []

    if receipt_list:
        return {
            "blocked": False,
            "answer": draft_answer,
            "claim_prob": 0.0,
            "backed_prob": 1.0,
            "ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    # Check timeout guard
    if (time.perf_counter() - t0) > budget_s:
        return {"blocked": False, "answer": draft_answer, "timeout": True}

    matches = ACTION_CLAIM_RE.findall(draft_answer or "")
    claim_prob = 0.90 if matches else 0.10
    backed_prob = 0.0

    if claim_prob >= CLAIM and backed_prob < BACKED:
        correction = (
            "Correction, sir: I have no verified tool receipt confirming that action was executed. "
            "No email, booking, or transaction was actually performed."
        )
        return {
            "blocked": True,
            "struck_claim": draft_answer,
            "answer": correction,
            "claim_prob": claim_prob,
            "backed_prob": backed_prob,
            "ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    return {
        "blocked": False,
        "answer": draft_answer,
        "claim_prob": claim_prob,
        "backed_prob": backed_prob,
        "ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
