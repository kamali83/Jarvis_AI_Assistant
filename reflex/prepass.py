"""Prepass: 5 reflex questions on every utterance (lane, complete, addressed, stakes, vault)."""

from __future__ import annotations

import re
from typing import Any

from persona import is_small_talk
from reflex.builders import choice, noul, score
from reflex.gates import ADDRESSED_ROOM, COMPLETE_FIRE, LANE_ACT, STAKES_CONFIRM
from reflex.reflex import ask

PREPASS_QUESTIONS = [
    choice("lane", ["vault", "remember", "smalltalk", "act", "clarify"], "Which lane does this utterance belong to?"),
    score("complete", "How likely is the user finished speaking this thought (0..1)?"),
    score("addressed", "How likely is this utterance addressed to JARVIS (0..1)?"),
    score("stakes", "How high are the stakes / side-effect risk (0..1)?"),
    noul("vault", "Does this utterance require looking up personal notes in the vault?"),
]

REMEMBER_RE = re.compile(r"^\s*(?:remember\s+that|note\s+to\s+self|don['’]?t\s+let\s+me\s+forget|log\s+this)\b", re.I)
ACT_RE = re.compile(r"\b(send|delete|pay|transfer|book|schedule|call|email|buy|cancel)\b", re.I)
HIGH_STAKES_RE = re.compile(r"\b(pay|transfer|wire|delete|remove|send|bank|password|ssn|card)\b", re.I)


def _rule_fallback(state: dict[str, Any], _questions: list[dict[str, Any]]) -> dict[str, Any]:
    text = str(state.get("utterance") or "").strip()
    words = text.split()
    wc = len(words)

    if REMEMBER_RE.match(text):
        lane = "remember"
        vault_prob = 0.25
    elif is_small_talk(text):
        lane = "smalltalk"
        vault_prob = 0.08
    elif ACT_RE.search(text):
        lane = "act"
        vault_prob = 0.55
    elif wc <= 2 and not text.endswith("?"):
        lane = "clarify"
        vault_prob = 0.35
    else:
        lane = "vault"
        vault_prob = 0.88

    # Prefix completeness heuristic (only high when punctuated or >= 5 words without trailing conjunction)
    trailing_conj = bool(words and words[-1].lower().strip(",.") in {"and", "or", "but", "the", "a", "to", "for", "of", "in"})
    if text.endswith(("?", ".", "!")) and wc >= 3:
        complete = 0.94
    elif wc >= 5 and not trailing_conj:
        complete = 0.86
    elif wc >= 3 and not trailing_conj:
        complete = 0.68
    else:
        complete = 0.35

    addressed = 0.92 if (state.get("direct_input", True) or "jarvis" in text.lower()) else 0.55
    stakes = 0.85 if HIGH_STAKES_RE.search(text) else (0.40 if ACT_RE.search(text) else 0.10)

    return {
        "lane": lane,
        "lane_conf": 0.85 if lane in ("remember", "smalltalk", "vault") else 0.65,
        "complete": complete,
        "addressed": addressed,
        "stakes": stakes,
        "vault": vault_prob,
    }


def run_prepass(utterance: str, direct_input: bool = True, jev_api_key: str = "") -> dict[str, Any]:
    """Run the 5-question prepass and compute deterministic gate verdicts."""
    res = ask(
        state={"utterance": utterance, "direct_input": direct_input},
        questions=PREPASS_QUESTIONS,
        purpose="prepass",
        deadline_ms=330,
        fallback_fn=_rule_fallback,
        api_key=jev_api_key,
    )
    ans = res["answers"]
    lane = str(ans.get("lane", "vault"))
    lane_conf = float(ans.get("lane_conf", 0.8))
    complete = float(ans.get("complete", 0.5))
    addressed = float(ans.get("addressed", 0.8))
    stakes = float(ans.get("stakes", 0.1))
    vault = float(ans.get("vault", 0.5))

    gates = {
        "early_dispatch": complete >= COMPLETE_FIRE and lane_conf >= LANE_ACT and stakes < STAKES_CONFIRM,
        "addressed_ok": addressed >= ADDRESSED_ROOM,
        "needs_confirm": stakes >= STAKES_CONFIRM,
        "check_vault": vault >= 0.45 and lane != "smalltalk",
    }
    return {
        "answers": ans,
        "gates": gates,
        "ms": res["ms"],
        "tokens": res["tokens"],
        "cost_usd": res["cost_usd"],
        "fallback": res["fallback"],
    }
