"""Desk Triage & Shadow Governor (Phase 2.6): <=12 cards/batch, 7 atomic nouls, AGREE/DIFF logging."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from reflex.gates import GOV_MONEY, GOV_SPEAK, GOV_URGENT, GOV_WEIGHTS

GOV_LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "governor.jsonl"
MAX_BATCH_CARDS = 12

NOUL_PATTERNS: dict[str, re.Pattern[str]] = {
    "money": re.compile(r"\b(invoice|payment|overdue|\$|wire|ach|retainer|billing|fee)\b", re.I),
    "waiting": re.compile(r"\b(waiting|pending|follow\s*up|no\s*reply|blocked\s*on)\b", re.I),
    "time": re.compile(r"\b(today|tomorrow|deadline|due|urgent|asap|renew(?:al)?)\b", re.I),
    "broken": re.compile(r"\b(error|failed|broken|down|outage|bug|crash|diverge)\b", re.I),
    "lead": re.compile(r"\b(proposal|prospect|demo|discovery|inbound|referral|audit)\b", re.I),
    "routine": re.compile(r"\b(weekly|standup|cadence|receipt|newsletter|digest|fyi)\b", re.I),
    "noise": re.compile(r"\b(unsubscribe|promo|spam|webinar|cold\s*pitch)\b", re.I),
}


def triage_card(card: dict[str, Any]) -> dict[str, Any]:
    """Score a single desk card using the 7 atomic nouls and attention formula."""
    text = f"{card.get('title', '')} {card.get('body', '')}".strip()
    nouls = {name: (0.85 if pat.search(text) else 0.05) for name, pat in NOUL_PATTERNS.items()}

    gov_score = sum(nouls[k] * GOV_WEIGHTS[k] for k in GOV_WEIGHTS)
    reply_p = max(nouls["waiting"], nouls["lead"], 0.25)
    urgent_p = max(nouls["time"], nouls["broken"], nouls["money"] * 0.8)

    attention = reply_p * 0.6 + urgent_p * 0.4
    if nouls["lead"] >= 0.5 or nouls["broken"] >= 0.5:
        attention *= 1.25
    if nouls["noise"] >= 0.5:
        attention *= 0.15

    return {
        "id": card.get("id"),
        "title": card.get("title", ""),
        "nouls": nouls,
        "gov_score": round(gov_score, 3),
        "attention": round(attention, 3),
        "speak": gov_score >= GOV_SPEAK,
        "urgent": urgent_p >= GOV_URGENT,
        "money_flag": nouls["money"] >= GOV_MONEY,
    }


def triage_batch(
    cards: list[dict[str, Any]],
    mode: str = "shadow",
    human_decisions: dict[str, bool] | None = None,
) -> dict[str, Any]:
    """Triage up to 12 cards per batch; in shadow mode log AGREE/DIFF vs human decisions."""
    batch = cards[:MAX_BATCH_CARDS]
    scored = [triage_card(c) for c in batch]
    scored.sort(key=lambda x: -x["attention"])

    shadow_records: list[dict[str, Any]] = []
    if mode == "shadow" and human_decisions:
        GOV_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with GOV_LOG_PATH.open("a", encoding="utf-8") as fh:
            for item in scored:
                cid = str(item["id"])
                if cid in human_decisions:
                    verdict = "AGREE" if item["speak"] == bool(human_decisions[cid]) else "DIFF"
                    rec = {"id": cid, "verdict": verdict, "gov_speak": item["speak"], "attention": item["attention"]}
                    shadow_records.append(rec)
                    fh.write(json.dumps(rec) + "\n")

    return {
        "mode": mode,
        "count": len(scored),
        "truncated": len(cards) > MAX_BATCH_CARDS,
        "cards": scored,
        "shadow_eval": shadow_records,
    }
