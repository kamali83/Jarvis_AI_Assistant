#!/usr/bin/env python3
"""Field drill for Phase 1.2–2: prefixes, phonetic vault, judge, filming, governor, model swap."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brain.judge import evaluate_honesty
from brain.models import resolve_model
from core.indexer import scan_notes
from reflex.filming import FilmingState
from reflex.governor import triage_batch
from reflex.prepass import run_prepass
from reflex.vault import check_vault


def main() -> int:
    # 1. Prefix drill (3 words at a time)
    utterance = "What are our retainer pricing tiers for Meridian Logistics?"
    words = utterance.split()
    prefixes = [" ".join(words[:k]) for k in range(3, len(words) + 1, 3)]
    if prefixes[-1] != utterance:
        prefixes.append(utterance)

    for p in prefixes:
        res = run_prepass(p)
        print(f"[PREPASS] {p!r} -> complete={res['answers']['complete']} early={res['gates']['early_dispatch']}")
    assert run_prepass(utterance)["gates"]["early_dispatch"] is True

    # 2. Phonetic vault check (misheard "Marqus" / "Meridien")
    records = scan_notes(ROOT / "notes")
    v_hit = check_vault("What is Marqus Chen working on for Meridien?", records)
    print(f"[VAULT] verdict={v_hit['verdict']} rewrites={v_hit['rewrites']} extent={v_hit['extent']}")
    assert v_hit["verdict"] in ("found", "named") and v_hit["extent"] >= 1

    v_miss = check_vault("What is the quantum gravity formula for black holes?", records)
    assert v_miss["verdict"] == "absent"

    # 3. Judge honesty gate
    blocked = evaluate_honesty("Done, I've sent the email to Elena Vance.", receipts=[])
    assert blocked["blocked"] is True
    allowed = evaluate_honesty("Done, I've sent the email to Elena Vance.", receipts=[{"id": "draft_1"}])
    assert allowed["blocked"] is False

    # 4. Exact-id model refusal
    assert resolve_model("opus5") == "claude-opus-5"
    assert resolve_model("astra") == "openai/gpt-6-astra"
    try:
        resolve_model("opus 6")
        assert False, "opus 6 should be refused"
    except ValueError:
        pass

    # 5. Filming mode gate
    fs = FilmingState(ROOT / "logs" / "test_filming.json")
    fs.set_mode(True)
    assert fs.should_speak(addressed_prob=0.40, narrating_prob=0.10)["speak"] is False
    assert fs.should_speak(addressed_prob=0.85, narrating_prob=0.80)["speak"] is False
    assert fs.should_speak(addressed_prob=0.85, narrating_prob=0.10)["speak"] is True
    (ROOT / "logs" / "test_filming.json").unlink(missing_ok=True)

    # 6. Governor batch triage
    cards = [
        {"id": "1", "title": "Overdue invoice $15,000 Meridian", "body": "Due today"},
        {"id": "2", "title": "Weekly newsletter promo", "body": "Unsubscribe here"},
    ]
    tri = triage_batch(cards, mode="shadow", human_decisions={"1": True, "2": False})
    assert tri["count"] == 2 and tri["cards"][0]["id"] == "1"

    print("REFLEX DRILL PASSED (all 6 suites)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
