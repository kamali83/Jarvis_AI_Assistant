from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
import unittest


GRAPH_SCRIPT_URL = "https://unpkg.com/3d-force-graph@1.73.3/dist/3d-force-graph.min.js"
GRAPH_SCRIPT_INTEGRITY = (
    "sha384-SIcVySj+Cd1g+cwoLNCdr/osXU15HLXCxfaSzFNkZICYeKS7I2YxhyggCijT8JHA"
)


class ScriptCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.scripts: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            self.scripts.append(dict(attrs))


class ExternalAssetSecurityTests(unittest.TestCase):
    def test_external_graph_script_is_version_and_integrity_pinned(self) -> None:
        html_path = Path(__file__).resolve().parents[1] / "viewer" / "index.html"
        parser = ScriptCollector()
        parser.feed(html_path.read_text())
        graph_scripts = [script for script in parser.scripts if script.get("src") == GRAPH_SCRIPT_URL]

        self.assertEqual(len(graph_scripts), 1)
        self.assertEqual(graph_scripts[0].get("integrity"), GRAPH_SCRIPT_INTEGRITY)
        self.assertEqual(graph_scripts[0].get("crossorigin"), "anonymous")


if __name__ == "__main__":
    unittest.main()
