"""F1 integration: independent Zstd dictionaries and inspector."""
import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

import zstandard as zstd
from src.houses.thoth_engine.article_inspector import ArticleInspector
from src.houses.thoth_engine.federated.hades_adapter import HadesAdapter
from src.houses.thoth_engine.federated.models import HadesSource


class MultiDictionaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.sources = []
        cls.texts = []
        for i in range(2):
            samples = [
                (f"arquivo{i} termo comum artigo {j} " +
                 (f"conteudo especifico {i} " * 30)).encode()
                for j in range(100)
            ]
            dictionary = zstd.train_dictionary(1024, samples)
            dp = cls.root / f"source{i}.zdict"
            dp.write_bytes(dictionary.as_bytes())
            db = cls.root / f"source{i}.db"
            text = f"termo comum arquivo{i} " + f"conteudo especifico {i} " * 20
            blob = zstd.ZstdCompressor(dict_data=dictionary).compress(text.encode())
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, path TEXT, title TEXT, compressed_content BLOB, raw_size INTEGER)")
                conn.execute("CREATE VIRTUAL TABLE articles_fts USING fts5(title, content)")
                conn.execute("INSERT INTO articles VALUES (1, ?, ?, ?, ?)",
                             (f"path{i}", f"arquivo{i}", blob, len(text.encode())))
                conn.execute("INSERT INTO articles_fts(rowid, title, content) VALUES (1, ?, ?)",
                             (f"arquivo{i}", text))
            cls.sources.append(HadesSource(f"source{i}", db, dp))
            cls.texts.append(text)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_independent_adapters(self):
        for source, expected in zip(self.sources, self.texts):
            with HadesAdapter(source) as adapter:
                rows = adapter.search("termo comum", 5)
                self.assertEqual(len(rows), 1)
                self.assertTrue(rows[0].snippet.startswith(expected[:100]))
                self.assertIn(f"arquivo{self.sources.index(source)}", rows[0].snippet)

    def test_inspector_explicit_dictionary(self):
        for source, expected in zip(self.sources, self.texts):
            inspector = ArticleInspector(str(source.db_path), dict_path=str(source.dict_path))
            result = inspector.inspect_article(article_id=1, verbose=False)
            self.assertTrue(result["decompression_ok"])
            self.assertTrue(result["size_match"])
            self.assertEqual(result["decompressed_text"], expected)

    def test_inspector_missing_dictionary(self):
        with self.assertRaises(FileNotFoundError):
            ArticleInspector(str(self.sources[0].db_path), dict_path=str(self.root / "missing.zdict"))


if __name__ == "__main__":
    unittest.main()
