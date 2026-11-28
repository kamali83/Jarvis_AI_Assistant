"""Keyword-overlap retrieval over indexed markdown notes."""

from __future__ import annotations

from collections import Counter
from math import isfinite, log
import re
from typing import Any

TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
STOPWORDS = {
    "the", "and", "for", "are", "but", "not", "you", "all", "can", "had",
    "her", "was", "one", "our", "out", "has", "his", "how", "man", "new",
    "now", "old", "see", "two", "way", "who", "did", "its", "let", "put",
    "say", "she", "too", "use", "what", "when", "where", "which", "why",
    "with", "from", "that", "this", "have", "they", "will", "your", "about",
    "into", "than", "then", "them", "these", "some", "would", "make", "like",
    "just", "know", "take", "into", "could", "there", "been", "being", "much",
    "does", "tell", "give", "show", "much", "many",
}


def tokenize(text: str) -> list[str]:
    """Extract lowercase alphanumeric tokens excluding common stopwords."""
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS]


def score_notes(
    query: str,
    records: list[dict[str, Any]],
    top_k: int = 6,
    title_weight: float = 4.0,
) -> list[dict[str, Any]]:
    """Rank notes using BM25-style lexical relevance with a weighted title field."""
    if top_k <= 0:
        return []
    if not isfinite(title_weight) or title_weight < 0:
        raise ValueError("title_weight must be a finite non-negative number")

    q_tokens = set(tokenize(query))
    if not q_tokens or not records:
        return []

    q_lower = query.lower().strip()
    tokenized: list[tuple[Counter[str], Counter[str], int, int, dict[str, Any]]] = []
    document_frequency: Counter[str] = Counter()
    total_body_length = 0
    total_title_length = 0

    for rec in records:
        title_counts = Counter(tokenize(str(rec.get("label", ""))))
        body_counts = Counter(tokenize(str(rec.get("text", ""))))
        title_length = sum(title_counts.values())
        body_length = sum(body_counts.values())
        tokenized.append((title_counts, body_counts, title_length, body_length, rec))
        total_title_length += title_length
        total_body_length += body_length
        document_frequency.update(set(title_counts) | set(body_counts))

    document_count = len(tokenized)
    average_title_length = total_title_length / document_count or 1.0
    average_body_length = total_body_length / document_count or 1.0
    k1 = 1.2
    b = 0.75
    scored: list[tuple[float, int, dict[str, Any]]] = []

    for index, (title_counts, body_counts, title_length, body_length, rec) in enumerate(tokenized):
        score = 0.0
        for token in q_tokens:
            frequency = document_frequency[token]
            inverse_document_frequency = log(1.0 + (document_count - frequency + 0.5) / (frequency + 0.5))

            body_tf = body_counts.get(token, 0)
            if body_tf:
                body_norm = k1 * (1.0 - b + b * body_length / average_body_length)
                score += inverse_document_frequency * (body_tf * (k1 + 1.0)) / (body_tf + body_norm)

            title_tf = title_counts.get(token, 0)
            if title_tf:
                title_norm = k1 * (1.0 - b + b * title_length / average_title_length)
                score += title_weight * inverse_document_frequency * (title_tf * (k1 + 1.0)) / (title_tf + title_norm)

        label = str(rec.get("label", ""))
        if label and label.lower() in q_lower:
            score += title_weight * 1.5
        if score > 0:
            scored.append((score, int(rec.get("id", index)), rec))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [rec for _, _, rec in scored[:top_k]]
