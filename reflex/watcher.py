#!/usr/bin/env python3
"""Tail logs/jarvis-reflex.jsonl in plain English."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from reflex.reflex import LOG_PATH, sanitize_log_answers


def format_entry(rec: dict) -> str:
    ans = sanitize_log_answers(rec.get("answers", {}))
    lane = ans.get("lane", "?")
    ms = rec.get("ms", 0)
    fb = "fallback" if rec.get("fallback") else "jev"
    utterance_chars = rec.get("utterance_chars")
    if not isinstance(utterance_chars, int):
        detail = "utterance withheld"
    else:
        detail = f"utterance={utterance_chars} chars"
    return f"[{rec.get('purpose', 'reflex')}] ({fb}, {ms}ms) lane={lane} :: {detail}"


def main() -> None:
    if not LOG_PATH.is_file():
        print(f"No reflex log yet at {LOG_PATH}")
        return
    with LOG_PATH.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                try:
                    print(format_entry(json.loads(line)))
                except json.JSONDecodeError:
                    pass
        if "--follow" in sys.argv:
            while True:
                line = fh.readline()
                if not line:
                    time.sleep(0.3)
                    continue
                try:
                    print(format_entry(json.loads(line)))
                except json.JSONDecodeError:
                    pass


if __name__ == "__main__":
    main()
