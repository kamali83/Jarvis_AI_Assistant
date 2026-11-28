"""Named-constant gate table (ROADMAP.md §5) — code owns permission, never the model."""

from __future__ import annotations

# Speech timing
FINISH_MS = 900
SILENCE_MS = 700
EARLY_STABLE_MS = 600

# Reflex gates (Jev)
LANE_ACT = 0.70
LANE_CLARIFY = 0.50
COMPLETE_FIRE = 0.85
ADDRESSED_ROOM = 0.80
STAKES_CONFIRM = 0.50

# Vault
FOUND = 0.70
ABSENT = 0.35
NOTE_KEEP = 0.40
NAMED_OPEN = 0.70

# Judge
CLAIM = 0.70
BACKED = 0.40
JUDGE_BUDGET_S = 0.8

# Filming
ADDRESSED_FILMING = 0.70
NARRATING_QUIET = 0.60

# Governor
GOV_SPEAK = 0.55
GOV_URGENT = 0.75
GOV_MONEY = 0.70
GOV_WEIGHTS: dict[str, float] = {
    "money": 0.30,
    "waiting": 0.25,
    "time": 0.25,
    "broken": 0.20,
    "lead": 0.30,
    "routine": -0.35,
    "noise": -0.40,
}

# Accounting
REFLEX_COST_PER_M_USD = 0.042
REFLEX_MODEL_ID = "jev-1.13.0"
