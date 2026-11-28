"""Vault Check (Phase 2.3): recall 40 + phonetic gram matching + verdict classification."""

from __future__ import annotations

import re
from typing import Any

from brain.retrieval import score_notes, tokenize
from reflex.gates import ABSENT, FOUND, NAMED_OPEN, NOTE_KEEP

PHONETIC_TABLE = str.maketrans({
    "c": "k",
    "q": "k",
    "d": "t",
    "v": "f",
    "b": "p",
    "z": "s",
})


def phonetic_fold(word: str) -> str:
    """Fold phonetically confusable consonants (c/k/q, d/t, v/f, b/p, z/s)."""
    w = re.sub(r"[^a-z0-9]", "", word.lower()).translate(PHONETIC_TABLE)
    return re.sub(r"(.)\1+", r"\1", w)


def char_trigrams(text: str) -> set[str]:
    s = f"_{text}_"
    if len(s) < 3:
        return {s}
    return {s[i : i + 3] for i in range(len(s) - 2)}


def phonetic_similarity(a: str, b: str) -> float:
    fa, fb = phonetic_fold(a), phonetic_fold(b)
    if not fa or not fb:
        return 0.0
    if fa == fb:
        return 1.0
    ta, tb = char_trigrams(fa), char_trigrams(fb)
    return len(ta & tb) / max(1, len(ta | tb))


def rewrite_misheard_query(query: str, records: list[dict[str, Any]]) -> tuple[str, list[tuple[str, str]]]:
    """Rewrite misheard words in query against known note labels/tokens using phonetic matching."""
    vocab: set[str] = set()
    for rec in records:
        vocab.update(tokenize(rec["label"]))

    rewrites: list[tuple[str, str]] = []
    out_tokens: list[str] = []
    for raw_tok in query.split():
        clean = re.sub(r"[^a-zA-Z0-9]", "", raw_tok).lower()
        if len(clean) >= 4 and clean not in vocab:
            best_word = None
            best_sim = 0.0
            for cand in vocab:
                if abs(len(cand) - len(clean)) > 3:
                    continue
                sim = phonetic_similarity(clean, cand)
                if sim > best_sim:
                    best_sim = sim
                    best_word = cand
            if best_word and best_sim >= 0.62:
                rewrites.append((raw_tok, best_word))
                out_tokens.append(best_word)
                continue
        out_tokens.append(raw_tok)
    return " ".join(out_tokens), rewrites


def check_vault(query: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    """Recall up to 40 notes, score presence/naming/extent, and return verdict."""
    rewritten, rewrites = rewrite_misheard_query(query, records)
    recall_40 = score_notes(rewritten, records, top_k=40)
    q_tokens = set(tokenize(rewritten))

    per_note: list[dict[str, Any]] = []
    named_hits = 0
    best_prob = 0.0

    for rec in recall_40:
        title_toks = set(tokenize(rec["label"]))
        body_toks = set(tokenize(rec["text"]))
        title_ov = len(q_tokens & title_toks) / max(1, len(title_toks))
        body_ov = len(q_tokens & body_toks) / max(1, len(q_tokens))
        prob = min(0.99, round(0.55 * body_ov + 0.45 * min(1.0, title_ov * 1.4), 3))
        if rec["label"].lower() in rewritten.lower():
            prob = max(prob, 0.90)
            named_hits += 1
        elif title_ov >= 0.5:
            named_hits += 1

        if prob >= NOTE_KEEP:
            per_note.append({"id": rec["id"], "label": rec["label"], "group": rec["group"], "prob": prob})
        if prob > best_prob:
            best_prob = prob

    named_score = min(1.0, named_hits / max(1, min(3, len(recall_40)))) if recall_40 else 0.0
    if named_score >= NAMED_OPEN and best_prob >= FOUND:
        verdict = "named"
    elif best_prob >= FOUND:
        verdict = "found"
    elif best_prob <= ABSENT:
        verdict = "absent"
    else:
        verdict = "unsure"

    return {
        "verdict": verdict,
        "has_prob": round(best_prob, 3),
        "named_score": round(named_score, 3),
        "extent": len(per_note),
        "rewritten_query": rewritten,
        "rewrites": rewrites,
        "per_note": per_note[:12],
    }
