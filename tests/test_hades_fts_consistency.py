import sqlite3

import pytest

from src.houses.thoth_engine.hades_indexer_v8 import HadesIndexerV8


@pytest.fixture
def indexer(tmp_path):
    obj = HadesIndexerV8.__new__(HadesIndexerV8)

    obj.db_path = str(tmp_path / "test.db")
    obj._current_batch = []
    obj._telemetry = {
        "batches": 0,
        "db_write_time": 0.0,
    }

    obj._init_schema()
    return obj


def article(path, title, content):
    return (
        path,
        title,
        content.encode("utf-8"),
        content,
        len(content.encode("utf-8")),
    )


def search(db_path, term):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(
            """
            SELECT rowid FROM articles_fts
            WHERE articles_fts MATCH ?
            """,
            (term,),
        ).fetchall()
    finally:
        conn.close()


def test_duplicate_in_same_batch(indexer):
    indexer._current_batch = [
        article("a", "Original", "primeiro"),
        article("a", "Duplicado", "segundo"),
    ]

    indexer.flush_to_hades()

    assert search(indexer.db_path, "primeiro")
    assert not search(indexer.db_path, "segundo")


def test_duplicate_in_later_batch(indexer):
    indexer._current_batch = [
        article("a", "Original", "primeiro"),
    ]
    indexer.flush_to_hades()

    indexer._current_batch = [
        article("a", "Duplicado", "segundo"),
    ]
    indexer.flush_to_hades()

    assert search(indexer.db_path, "primeiro")
    assert not search(indexer.db_path, "segundo")