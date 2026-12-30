"""F1: strict search must report corrupt content instead of hiding it."""
import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

from src.houses.thoth_engine.searcher import NexusSearcher
from src.houses.thoth_engine.federated.engine import FederatedEngine
from src.houses.thoth_engine.federated.models import HadesSource


class SearchFailureTests(unittest.TestCase):
    def test_structurally_corrupt_source_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "broken_schema.db"

            # A tabela articles existe, mas o índice FTS5 está ausente.
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("""
                    CREATE TABLE articles (
                        id INTEGER PRIMARY KEY,
                        path TEXT,
                        title TEXT,
                        compressed_content BLOB,
                        raw_size INTEGER
                    )
                """)

            response = FederatedEngine(
                [HadesSource("broken_schema", db)]
            ).search("termo")

            self.assertEqual(response.results, ())
            self.assertEqual(len(response.failures), 1)
            self.assertIn("articles_fts", response.failures[0].error)
    def test_corrupt_article_does_not_fail_federated_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "broken.db"
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, path TEXT, title TEXT, compressed_content BLOB, raw_size INTEGER)")
                conn.execute("CREATE VIRTUAL TABLE articles_fts USING fts5(title, content)")
                conn.execute("INSERT INTO articles VALUES (1, 'path', 'title', ?, 10)", (b"bad",))
                conn.execute("INSERT INTO articles_fts(rowid, title, content) VALUES (1, 'title', 'termo')")
            searcher = NexusSearcher(str(db), "")
            try:
                self.assertIn("Erro na descompressão", searcher.search("termo")[0]["snippet"])
                searcher.raise_search_errors = True
                with self.assertRaises(Exception):
                    searcher.search("termo")
            finally:
                searcher.close()
            response = FederatedEngine([HadesSource("broken", db)]).search("termo")

            self.assertEqual(response.failures, ())
            self.assertEqual(len(response.results), 1)
            self.assertIn(
                "Erro na descompressão",
                response.results[0].snippet,
            )
            self.assertEqual(response.results, ())


if __name__ == "__main__":
    unittest.main()
