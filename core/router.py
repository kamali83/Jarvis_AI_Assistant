"""Voice/text route matching checked before the brain."""

from __future__ import annotations

import re

REMEMBER_PREFIX_RE = re.compile(
    r"^\s*(?:remember\s+that|note\s+to\s+self|don['’]?t\s+let\s+me\s+forget|log\s+this)\s*[:,-]?\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)


def extract_remember_body(text: str) -> str | None:
    """Return the note body if text starts with a Total Recall trigger, else None."""
    m = REMEMBER_PREFIX_RE.match(text or "")
    if not m:
        return None
    body = m.group(1).strip()
    return body if body else None
