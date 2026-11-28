from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from core.indexer import build_graph, scan_notes


class GalaxyPromptTests(unittest.TestCase):
    def test_node_ids_excerpts_groups_and_connections(self) -> None:
        with TemporaryDirectory() as temp:
            notes = Path(temp)
            (notes / "clients").mkdir()
            (notes / "strategy").mkdir()
            (notes / "clients" / "Alpha-Client.md").write_text(
                "# Alpha client\n\nSee Beta Project and [[Common Topic]].\n", encoding="utf-8"
            )
            (notes / "strategy" / "Beta-Project.md").write_text(
                "# Beta project\n\nShared reference [[Common Topic]].\n", encoding="utf-8"
            )
            (notes / "strategy" / "Gamma-Project.md").write_text(
                "# Gamma project\n\nShared reference [[Common Topic]].\n", encoding="utf-8"
            )

            graph = build_graph(notes)
            records = scan_notes(notes)

        self.assertEqual([node["id"] for node in graph["nodes"]], list(range(len(graph["nodes"]))))
        self.assertEqual(graph["nodes"][0]["group"], "clients")
        self.assertTrue(all(len(node["excerpt"]) <= 700 for node in graph["nodes"]))
        self.assertEqual([record["rel_path"] for record in records], [
            "clients/Alpha-Client.md",
            "strategy/Beta-Project.md",
            "strategy/Gamma-Project.md",
        ])
        edges = {(link["source"], link["target"]) for link in graph["links"]}
        self.assertIn((0, 1), edges)
        self.assertIn((0, 2), edges)
        self.assertIn((1, 2), edges)


if __name__ == "__main__":
    unittest.main()
