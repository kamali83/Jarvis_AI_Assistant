"""Core note indexer and graph builder for JARVIS (Python 3 stdlib only)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from threading import Lock
from typing import Any

WIKILINK_RE = re.compile(r"\[\[([^\[\]|]+)(?:\|[^\[\]]+)?\]\]")
HEADING_OR_FRONTMATTER_RE = re.compile(r"^---\s*\n.*?\n---\s*\n", re.DOTALL)


def _clean_excerpt(text: str, max_chars: int = 700) -> str:
    """Return a clean ~700-character excerpt from markdown text."""
    stripped = HEADING_OR_FRONTMATTER_RE.sub("", text).strip()
    lines = [line.strip() for line in stripped.splitlines() if line.strip()]
    joined = " ".join(lines)
    joined = re.sub(r"\s+", " ", joined).strip()
    if len(joined) <= max_chars:
        return joined
    cutoff = joined.rfind(" ", 0, max_chars - 1)
    if cutoff < max_chars // 2:
        cutoff = max_chars - 1
    return joined[:cutoff].rstrip(" ,;:") + "…"


def _extract_wikilinks(text: str) -> set[str]:
    """Extract normalized [[wikilink]] targets from markdown text."""
    return {m.group(1).strip().lower() for m in WIKILINK_RE.finditer(text) if m.group(1).strip()}


def scan_notes(notes_dir: Path) -> list[dict[str, Any]]:
    """Scan all .md files under notes_dir in deterministic order."""
    if not notes_dir.exists():
        return []

    md_files = sorted(
        (p for p in notes_dir.rglob("*.md") if p.is_file()),
        key=lambda p: str(p.relative_to(notes_dir)).lower(),
    )

    records: list[dict[str, Any]] = []
    for idx, path in enumerate(md_files):
        rel = path.relative_to(notes_dir)
        group = rel.parts[0] if len(rel.parts) > 1 else "general"
        label = path.stem.replace("_", " ").replace("-", " ").strip()
        raw_text = path.read_text(encoding="utf-8", errors="replace")
        records.append(
            {
                "id": idx,
                "label": label,
                "stem": path.stem.lower(),
                "group": group,
                "rel_path": rel.as_posix(),
                "excerpt": _clean_excerpt(raw_text, 700),
                "text": raw_text,
                "wikilinks": _extract_wikilinks(raw_text),
            }
        )
    return records


class NotesIndexCache:
    """Cache parsed note records and refresh when vault files change."""

    def __init__(self, notes_dir: Path) -> None:
        self._notes_dir = notes_dir
        self._lock = Lock()
        self._signature: tuple[tuple[str, int, int, int], ...] | None = None
        self._records: list[dict[str, Any]] = []

    def _file_signature(self) -> tuple[tuple[str, int, int, int], ...]:
        if not self._notes_dir.is_dir():
            return ()
        files = sorted(
            (path for path in self._notes_dir.rglob("*.md") if path.is_file()),
            key=lambda path: str(path.relative_to(self._notes_dir)).lower(),
        )
        signature: list[tuple[str, int, int, int]] = []
        for path in files:
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue
            signature.append((
                path.relative_to(self._notes_dir).as_posix(),
                stat.st_mtime_ns,
                stat.st_size,
                stat.st_ino,
            ))
        return tuple(signature)

    def scan(self) -> list[dict[str, Any]]:
        with self._lock:
            signature = self._file_signature()
            if signature != self._signature:
                self._records = scan_notes(self._notes_dir)
                self._signature = signature
            return list(self._records)


def build_graph(notes_dir: Path) -> dict[str, Any]:
    """Build {nodes, links} where every node id equals its array index."""
    records = scan_notes(notes_dir)
    nodes = [
        {
            "id": rec["id"],
            "label": rec["label"],
            "group": rec["group"],
            "excerpt": rec["excerpt"],
        }
        for rec in records
    ]

    # Precompile title patterns for mention detection
    title_patterns: list[tuple[int, re.Pattern[str]]] = []
    for rec in records:
        label_clean = rec["label"].strip()
        if len(label_clean) >= 3:
            pat = re.compile(r"(?<!\w)" + re.escape(label_clean) + r"(?!\w)", re.IGNORECASE)
            title_patterns.append((rec["id"], pat))

    edge_set: set[tuple[int, int]] = set()
    n = len(records)

    for i in range(n):
        rec_i = records[i]
        text_i = rec_i["text"]
        links_i = rec_i["wikilinks"]

        # Direct title mentions from i -> j
        for j, pat in title_patterns:
            if i != j and pat.search(text_i):
                a, b = (i, j) if i < j else (j, i)
                edge_set.add((a, b))

        # Direct [[wikilink]] to another note's label/stem OR shared [[wikilink]]
        for j in range(i + 1, n):
            rec_j = records[j]
            links_j = rec_j["wikilinks"]
            label_i_low = rec_i["label"].lower()
            label_j_low = rec_j["label"].lower()
            direct_wiki = (
                label_j_low in links_i
                or rec_j["stem"] in links_i
                or label_i_low in links_j
                or rec_i["stem"] in links_j
            )
            shared_wiki = bool(links_i & links_j)
            if direct_wiki or shared_wiki:
                edge_set.add((i, j))

    links = [{"source": a, "target": b} for a, b in sorted(edge_set)]
    return {"nodes": nodes, "links": links}


def write_graph_js(notes_dir: Path, output_js: Path) -> dict[str, Any]:
    """Build the graph and write viewer/graph-data.js."""
    graph = build_graph(notes_dir)
    output_js.parent.mkdir(parents=True, exist_ok=True)
    payload = "const GRAPH = " + json.dumps(graph, indent=2, ensure_ascii=False) + ";\n"
    output_js.write_text(payload, encoding="utf-8")
    return graph
