import json
from pathlib import Path
import sqlite3
import pytest

from src.houses.thoth_engine.multi_zim import run_many, source_key


class FakePipeline:
    calls = []

    def __init__(self, zim, db, **kwargs):
        self.zim, self.db = zim, db
        self.calls.append((zim, kwargs))

    async def run(self):
        conn = sqlite3.connect(self.db)

        try:
            conn.execute("""
                CREATE TABLE articles (
                    id INTEGER PRIMARY KEY,
                    path TEXT UNIQUE,
                    title TEXT,
                    summary TEXT
                )
            """)

            conn.execute("""
                CREATE VIRTUAL TABLE articles_fts USING fts5(
                    title,
                    summary,
                    content='',
                    tokenize='porter unicode61 remove_diacritics 2'
                )
            """)

            conn.execute("""
                INSERT INTO articles (id, path, title, summary)
                VALUES (1, 'test', 'Test', 'Test article')
            """)

            conn.execute("""
                INSERT INTO articles_fts (rowid, title, summary)
                VALUES (1, 'Test', 'Test article')
            """)

            conn.commit()

        finally:
            conn.close()

def test_multiple_and_resume(tmp_path):
    FakePipeline.calls = []
    a, b = tmp_path / "a.zim", tmp_path / "b.zim"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    out = tmp_path / "out"
    assert run_many([a, b], out, batch=12, pipeline_factory=FakePipeline) == []
    assert len(FakePipeline.calls) == 2
    assert FakePipeline.calls[0][1]["batch_size"] == 12
    assert (out / (source_key(a) + ".db")).exists()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert all(v["status"] == "complete" for v in manifest["sources"].values())
    assert run_many([a, b], out, batch=12, pipeline_factory=FakePipeline) == []
    assert len(FakePipeline.calls) == 2


def test_changed_source_is_not_overwritten(tmp_path):
    a = tmp_path / "a.zim"
    a.write_bytes(b"a")
    out = tmp_path / "out"
    run_many([a], out, pipeline_factory=FakePipeline)
    a.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Fonte alterada"):
        run_many([a], out, pipeline_factory=FakePipeline)


def test_failure_preserves_partial_and_continues(tmp_path):
    class Failing(FakePipeline):
        async def run(self):
            if self.zim.endswith("a.zim"):
                Path(self.db).write_bytes(b"partial")
                raise RuntimeError("test failure")
            await super().run()

    a, b = tmp_path / "a.zim", tmp_path / "b.zim"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    out = tmp_path / "out"
    failures = run_many([a, b], out, pipeline_factory=Failing)
    assert len(failures) == 1
    assert (out / (source_key(a) + ".partial.db")).exists()
    assert not (out / (source_key(a) + ".db")).exists()
    assert (out / (source_key(b) + ".db")).exists()


def test_duplicate_and_dictionary_count(tmp_path):
    a = tmp_path / "a.zim"
    a.write_bytes(b"a")
    with pytest.raises(ValueError):
        run_many([a, a], tmp_path / "out")
    with pytest.raises(ValueError):
        run_many([a], tmp_path / "out", dictionaries=["x", "y"])

def test_invalid_database_is_not_published(tmp_path):
    class InvalidPipeline(FakePipeline):
        async def run(self):
            Path(self.db).write_bytes(b"invalid-database")

    a = tmp_path / "a.zim"
    a.write_bytes(b"a")

    out = tmp_path / "out"

    failures = run_many(
        [a],
        out,
        pipeline_factory=InvalidPipeline,
    )

    assert len(failures) == 1

    assert (out / (source_key(a) + ".partial.db")).exists()
    assert not (out / (source_key(a) + ".db")).exists()

    manifest = json.loads(
        (out / "manifest.json").read_text(encoding="utf-8")
    )

    entry = manifest["sources"][source_key(a)]

    assert entry["status"] == "failed"
    assert "error" in entry
