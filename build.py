#!/usr/bin/env python3
"""Build viewer/graph-data.js from ./notes markdown files (stdlib only)."""

from __future__ import annotations

import argparse
from pathlib import Path

from core.indexer import write_graph_js


def main() -> None:
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Index markdown notes into viewer/graph-data.js")
    parser.add_argument("--notes", type=Path, default=root / "notes", help="Path to notes folder")
    parser.add_argument(
        "--out",
        type=Path,
        default=root / "viewer" / "graph-data.js",
        help="Output JS file path",
    )
    args = parser.parse_args()

    args.notes.mkdir(parents=True, exist_ok=True)
    graph = write_graph_js(args.notes, args.out)
    print(f"Indexed {len(graph['nodes'])} nodes and {len(graph['links'])} links -> {args.out}")


if __name__ == "__main__":
    main()
