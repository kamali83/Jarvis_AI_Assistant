"""Typed question builders for the reflex probability layer."""

from __future__ import annotations

from typing import Any


def noul(name: str, question: str) -> dict[str, Any]:
    """Boolean probability question (0.0..1.0)."""
    return {"name": name, "kind": "noul", "question": question}


def choice(name: str, options: list[str], question: str) -> dict[str, Any]:
    """Categorical choice question returning probabilities per option."""
    return {"name": name, "kind": "choice", "options": options, "question": question}


def score(name: str, question: str) -> dict[str, Any]:
    """Continuous 0.0..1.0 score question."""
    return {"name": name, "kind": "score", "question": question}
