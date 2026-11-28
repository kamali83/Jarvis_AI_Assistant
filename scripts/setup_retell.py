#!/usr/bin/env python3
"""Validate Retell phone setup without creating agents or placing calls."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from channels.retell import RetellError, RetellService


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify-agent",
        action="store_true",
        help="make a read-only Retell API request to verify the configured agent exists and is ready",
    )
    args = parser.parse_args()
    service = RetellService()
    status = service.status()
    if not status.get("configured"):
        print(json.dumps({"ready": False, "configuration": status}, sort_keys=True))
        return 1

    result = {
        "ready": True,
        "configured": status,
        "enabled_tool": "phone.call_me must be explicitly added to enabled_tools",
        "live_call_placed": False,
    }
    if args.verify_agent:
        try:
            agent = service.verify_agent_setup()
        except RetellError as exc:
            print(json.dumps({"ready": False, "error": str(exc), "live_call_placed": False}, sort_keys=True))
            return 1
        result["agent"] = agent
        result["ready"] = bool(
            agent["agent_configured"]
            and agent["agent_matches"]
            and agent["published"]
            and agent["voice_configured"]
            and agent["response_engine_configured"]
        )
    else:
        result["agent_verification"] = "not checked; no network request made"
    print(json.dumps(result, sort_keys=True))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
