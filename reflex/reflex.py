"""Reflex bay: ask() -> TypeSafe AI Jev or deterministic local fallback, never raises."""

from __future__ import annotations

import json
import math
import time
import urllib.request
from pathlib import Path
from threading import Lock
from typing import Any, Callable

from reflex.gates import REFLEX_COST_PER_M_USD, REFLEX_MODEL_ID

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "jarvis-reflex.jsonl"
JEV_ENDPOINT = "https://api.typesafe.ai/v1/reflex"
SAFE_LANES = {"vault", "remember", "smalltalk", "act", "clarify"}
SAFE_PROBABILITY_FIELDS = {"lane_conf", "complete", "addressed", "stakes", "vault"}


def sanitize_log_answers(answers: Any) -> dict[str, Any]:
    """Keep only bounded prepass categories and probabilities in persistent logs."""
    if not isinstance(answers, dict):
        return {}
    safe: dict[str, Any] = {}
    lane = answers.get("lane")
    if isinstance(lane, str) and lane in SAFE_LANES:
        safe["lane"] = lane
    for field in SAFE_PROBABILITY_FIELDS:
        value = answers.get(field)
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and 0.0 <= value <= 1.0
            and math.isfinite(value)
        ):
            safe[field] = round(float(value), 3)
    return safe


class ReflexBay:
    """Manages reflex calls, latency/cost accounting, JSONL logging, and boot tally."""

    def __init__(self, log_path: Path = LOG_PATH) -> None:
        self._log_path = log_path
        self._lock = Lock()
        self.total_calls = 0
        self.total_tokens = 0
        self.total_cost_usd = 0.0
        self.last_ms = 0.0
        self.fallback_calls = 0
        self.rebuild_tally()

    def rebuild_tally(self) -> None:
        with self._lock:
            self.total_calls = 0
            self.total_tokens = 0
            self.total_cost_usd = 0.0
            self.fallback_calls = 0
            if not self._log_path.is_file():
                return
            for line in self._log_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                self.total_calls += 1
                self.total_tokens += int(rec.get("tokens", 0))
                self.total_cost_usd += float(rec.get("cost_usd", 0.0))
                if rec.get("fallback"):
                    self.fallback_calls += 1

    def _append_log(self, entry: dict[str, Any]) -> None:
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            with self._log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def tail(self, n: int = 5) -> list[dict[str, Any]]:
        n = max(1, min(int(n), 100))
        if not self._log_path.is_file():
            return []
        lines = self._log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        out: list[dict[str, Any]] = []
        for line in lines[-n:]:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict):
                continue
            safe_rec = dict(rec)
            legacy_utterance = safe_rec.pop("utterance", None)
            if legacy_utterance is not None:
                safe_rec.setdefault("utterance_chars", len(str(legacy_utterance)))
            if "answers" in safe_rec:
                safe_rec["answers"] = sanitize_log_answers(safe_rec["answers"])
            out.append(safe_rec)
        return out

    def diag(self) -> dict[str, Any]:
        with self._lock:
            return {
                "healthy": True,
                "model": REFLEX_MODEL_ID,
                "total_calls": self.total_calls,
                "fallback_calls": self.fallback_calls,
                "total_tokens": self.total_tokens,
                "total_cost_usd": round(self.total_cost_usd, 6),
                "last_ms": round(self.last_ms, 2),
                "log_path": str(self._log_path),
            }


BAY = ReflexBay()


def ask(
    state: dict[str, Any],
    questions: list[dict[str, Any]],
    purpose: str,
    deadline_ms: int = 330,
    fallback_fn: Callable[[dict[str, Any], list[dict[str, Any]]], dict[str, Any]] | None = None,
    api_key: str = "",
) -> dict[str, Any]:
    """Execute a reflex batch with strict deadline; NEVER raises (falls back cleanly)."""
    t0 = time.perf_counter()
    used_fallback = False
    tokens = 0
    answers: dict[str, Any] = {}

    if api_key and api_key != "PUT-YOUR-KEY-HERE":
        try:
            payload = {
                "model": REFLEX_MODEL_ID,
                "purpose": purpose,
                "state": state,
                "questions": questions,
            }
            req = urllib.request.Request(
                JEV_ENDPOINT,
                data=json.dumps(payload).encode("utf-8"),
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
            )
            with urllib.request.urlopen(req, timeout=max(0.1, deadline_ms / 1000.0)) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                answers = data.get("answers", {})
                tokens = int(data.get("tokens", 0))
        except Exception:
            used_fallback = True
    else:
        used_fallback = True

    if used_fallback or not answers:
        used_fallback = True
        if fallback_fn is not None:
            answers = fallback_fn(state, questions)
        else:
            answers = {q["name"]: 0.5 for q in questions}
        tokens = max(24, len(json.dumps(state)) // 4 + len(questions) * 12)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    cost_usd = (tokens / 1_000_000.0) * REFLEX_COST_PER_M_USD

    with BAY._lock:
        BAY.total_calls += 1
        BAY.total_tokens += tokens
        BAY.total_cost_usd += cost_usd
        BAY.last_ms = elapsed_ms
        if used_fallback:
            BAY.fallback_calls += 1

    entry = {
        "ts": time.time(),
        "purpose": purpose,
        "ms": round(elapsed_ms, 2),
        "tokens": tokens,
        "cost_usd": round(cost_usd, 7),
        "fallback": used_fallback,
        "utterance_chars": len(str(state.get("utterance", ""))),
        "answers": sanitize_log_answers(answers),
    }
    BAY._append_log(entry)
    return {"answers": answers, "ms": round(elapsed_ms, 2), "tokens": tokens, "cost_usd": cost_usd, "fallback": used_fallback}
