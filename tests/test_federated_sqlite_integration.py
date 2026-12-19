"""Integration tests for federated search over independent SQLite Hades databases.

These fixtures use real SQLite FTS5 tables and the production NexusSearcher /
HadesAdapter path. They never touch the repository's data/ databases.
"""
import sqlite3

import zstandard as zstd

from src.houses.thoth_engine.federated import FederatedEngine, HadesSource


def _create_hades(path, records):
    """Create a minimal Hades-compatible database with Zstd-pure article blobs."""
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """
            CREATE TABLE articles (
                id INTEGER PRIMARY KEY,
                path TEXT,
                title TEXT,
                compressed_content BLOB,
                raw_size INTEGER
            )
            """
        )
        conn.execute(
            "CREATE VIRTUAL TABLE articles_fts USING fts5(title, summary)"
        )
        compressor = zstd.ZstdCompressor()
        for record_id, article_path, title, summary, content in records:
            blob = compressor.compress(content.encode("utf-8"))
            conn.execute(
                """
                INSERT INTO articles
                    (id, path, title, compressed_content, raw_size)
                VALUES (?, ?, ?, ?, ?)
                """,
                (record_id, article_path, title, blob, len(content.encode("utf-8"))),
            )
            conn.execute(
                "INSERT INTO articles_fts(rowid, title, summary) VALUES (?, ?, ?)",
                (record_id, title, summary),
            )
        conn.commit()
    finally:
        conn.close()


def test_real_sqlite_sources_merge_deduplicate_and_isolate_failure(tmp_path):
    first_db = tmp_path / "hades_first.db"
    second_db = tmp_path / "hades_second.db"
    broken_db = tmp_path / "hades_broken.db"

    _create_hades(
        first_db,
        [
            (1, "A/Shared", "Shared Python", "Python shared reference", "Python content from first Hades."),
            (2, "A/First", "First Python", "Python first-only reference", "Unique Python content from first Hades."),
        ],
    )
    _create_hades(
        second_db,
        [
            (10, "A/Shared", "Shared Python", "Python shared reference", "Python content from second Hades."),
            (11, "A/Second", "Second Python", "Python second-only reference", "Unique Python content from second Hades."),
        ],
    )
    # A zero-byte SQLite file opens, but fails the Hades schema check.
    broken_db.touch()

    engine = FederatedEngine(
        [
            HadesSource("first", first_db),
            HadesSource("second", second_db),
            HadesSource("broken", broken_db),
        ]
    )
    response = engine.search("Python", limit=10)

    assert response.sources_queried == 3
    assert [failure.source_id for failure in response.failures] == ["broken"]
    assert len(response.results) == 3

    by_path = {result.path: result for result in response.results}
    assert set(by_path) == {"A/Shared", "A/First", "A/Second"}

    shared = by_path["A/Shared"]
    assert {(ref.source_id, ref.record_id) for ref in shared.source_refs} == {
        ("first", 1),
        ("second", 10),
    }
    assert shared.score > by_path["A/First"].score
    assert shared.score > by_path["A/Second"].score

    assert "Python" in shared.snippet
    assert "Python" in by_path["A/First"].snippet
    assert "Python" in by_path["A/Second"].snippet


def test_pathless_records_from_different_sources_are_not_collapsed():
    from src.houses.thoth_engine.federated import SearchResult, SourceRef, reciprocal_rank_fusion

    first = SearchResult(
        "first", 1, "Untitled", "", "first snippet",
        source_refs=(SourceRef("first", 1),),
    )
    second = SearchResult(
        "second", 1, "Untitled", "", "second snippet",
        source_refs=(SourceRef("second", 1),),
    )

    results = reciprocal_rank_fusion([[first], [second]], limit=10)

    assert len(results) == 2
    assert {result.source_id for result in results} == {"first", "second"}


def test_empty_search_and_punctuation_query_are_safe(tmp_path):
    db = tmp_path / "hades_query_edges.db"
    _create_hades(
        db,
        [
            (1, "A/Cpp", "C++ Python", "C++ and Python tooling", "C++ works with Python."),
        ],
    )
    engine = FederatedEngine([HadesSource("edge", db)])

    empty = engine.search("term_that_does_not_exist", limit=10)
    punctuation = engine.search("C++ / Python", limit=10)

    assert empty.results == ()
    assert empty.failures == ()
    assert len(punctuation.results) == 1
    assert punctuation.results[0].title == "C++ Python"


def test_decompression_failure_is_reported_in_snippet_without_losing_hit(tmp_path):
    db = tmp_path / "hades_bad_blob.db"
    conn = sqlite3.connect(db)
    try:
        conn.execute(
            """
            CREATE TABLE articles (
                id INTEGER PRIMARY KEY,
                path TEXT,
                title TEXT,
                compressed_content BLOB,
                raw_size INTEGER
            )
            """
        )
        conn.execute(
            "CREATE VIRTUAL TABLE articles_fts USING fts5(title, summary)"
        )
        conn.execute(
            "INSERT INTO articles VALUES (?, ?, ?, ?, ?)",
            (7, "A/Broken", "Python broken blob", b"\\x01not-a-valid-pattern-payload", 10),
        )
        conn.execute(
            "INSERT INTO articles_fts(rowid, title, summary) VALUES (?, ?, ?)",
            (7, "Python broken blob", "Python diagnostic"),
        )
        conn.commit()
    finally:
        conn.close()

    response = FederatedEngine([HadesSource("bad_blob", db)]).search("Python")

    assert len(response.results) == 1
    assert response.failures == ()
    assert response.results[0].record_id == 7
    assert "[Erro na descompressão:" in response.results[0].snippet
