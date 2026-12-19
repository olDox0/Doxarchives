import sqlite3

import pytest

from src.houses.thoth_engine.federated import (
    FederatedEngine,
    HadesSource,
    SearchResult,
    SourceRef,
    reciprocal_rank_fusion,
)


def hit(source, rid, title, path, rank=None):
    return SearchResult(
        source, rid, title, path, f"snippet {title}", rank,
        source_refs=(SourceRef(source, rid),),
    )


def test_rrf_combines_rankings_and_deduplicates_across_sources():
    a = [hit("a", 1, "Alpha", "A/Alpha", -20), hit("a", 2, "Beta", "A/Beta", -10)]
    b = [hit("b", 9, "Beta", "A/Beta", -900), hit("b", 8, "Gamma", "A/Gamma", -1)]
    results = reciprocal_rank_fusion([a, b], k=60, limit=10)
    assert [r.title for r in results] == ["Beta", "Alpha", "Gamma"]
    beta = results[0]
    assert beta.source_refs == (SourceRef("a", 2), SourceRef("b", 9))
    assert beta.score == pytest.approx((1 / 62) + (1 / 61))


def test_rrf_rejects_invalid_parameters():
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([], k=0)
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([], limit=-1)


class FakeAdapter:
    data = {}
    broken = set()

    def __init__(self, source):
        self.source = source

    def __enter__(self):
        if self.source.source_id in self.broken:
            raise OSError("source unavailable")
        return self

    def __exit__(self, *args):
        return False

    def search(self, query, limit):
        return self.data.get(self.source.source_id, [])[:limit]


def test_engine_queries_all_enabled_sources_and_isolates_failure():
    FakeAdapter.data = {
        "one": [hit("one", 1, "Shared", "wiki/Shared"), hit("one", 2, "One", "wiki/One")],
        "two": [hit("two", 3, "Shared", "wiki/Shared"), hit("two", 4, "Two", "wiki/Two")],
    }
    FakeAdapter.broken = {"broken"}
    engine = FederatedEngine(
        [
            HadesSource("one", "one.db"),
            HadesSource("two", "two.db"),
            HadesSource("broken", "broken.db"),
            HadesSource("disabled", "off.db", enabled=False),
        ],
        adapter_factory=FakeAdapter,
    )
    response = engine.search("test", limit=10)
    assert response.sources_queried == 3
    assert len(response.failures) == 1
    assert response.failures[0].source_id == "broken"
    assert {r.title for r in response.results} == {"Shared", "One", "Two"}
    shared = next(r for r in response.results if r.title == "Shared")
    assert len(shared.source_refs) == 2


def test_engine_empty_query_does_not_open_sources():
    FakeAdapter.broken = {"x"}
    response = FederatedEngine(
        [HadesSource("x", "x.db")], adapter_factory=FakeAdapter
    ).search("  ")
    assert response.sources_queried == 0
    assert response.results == ()
    assert response.failures == ()


def test_duplicate_source_ids_are_rejected():
    with pytest.raises(ValueError):
        FederatedEngine(
            [HadesSource("same", "a.db"), HadesSource("same", "b.db")]
        )


def test_hades_adapter_uses_explicit_dictionary_and_checks_schema(tmp_path):
    from src.houses.thoth_engine.federated.hades_adapter import HadesAdapter

    db = tmp_path / "valid.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE articles_fts(content TEXT)")
    conn.execute(
        "CREATE TABLE articles(id INTEGER, path TEXT, title TEXT, "
        "compressed_content BLOB, raw_size INTEGER)"
    )
    conn.commit()
    conn.close()
    calls = {}

    class FakeSearcher:
        def __init__(self, path, dictionary):
            calls["args"] = (path, dictionary)
            self.conn = sqlite3.connect(path)

        def search(self, query, limit):
            return [{
                "id": 1,
                "path": "p",
                "title": "T",
                "snippet": "S",
                "rank": -1.0,
            }]

        def close(self):
            self.conn.close()

    with HadesAdapter(
        HadesSource("fixture", db), searcher_factory=FakeSearcher
    ) as adapter:
        result = adapter.search("q", 5)

    assert calls["args"] == (str(db), "")
    assert result[0].source_id == "fixture"
    assert result[0].record_id == 1


def test_hades_adapter_rejects_zero_byte_or_incompatible_database(tmp_path):
    from src.houses.thoth_engine.federated.hades_adapter import HadesAdapter

    db = tmp_path / "empty.db"
    db.touch()

    class FakeSearcher:
        def __init__(self, path, dictionary):
            self.conn = sqlite3.connect(path)

        def close(self):
            self.conn.close()

    with pytest.raises(sqlite3.OperationalError):
        with HadesAdapter(
            HadesSource("empty", db), searcher_factory=FakeSearcher
        ):
            pass
