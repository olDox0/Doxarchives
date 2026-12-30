"""Lifecycle and safety tests for the production Hades adapter."""
import sqlite3

import pytest

from src.houses.thoth_engine.federated import HadesSource, SearchResult, SourceRef
from src.houses.thoth_engine.federated.hades_adapter import HadesAdapter


class TrackingSearcher:
    def __init__(self, path, dictionary=""):
        self.conn = sqlite3.connect(path)
        self.raise_search_errors = False
        self.closed = False
        self.rows = []

    def search(self, query, limit):
        if isinstance(self.rows, Exception):
            raise self.rows
        return self.rows[:limit]

    def close(self):
        self.closed = True
        self.conn.close()


def _valid_hades(path):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE articles_fts(content TEXT)")
    conn.execute(
        "CREATE TABLE articles("
        "id INTEGER, path TEXT, title TEXT, compressed_content BLOB, raw_size INTEGER)"
    )
    conn.commit()
    conn.close()


def test_missing_database_is_not_created_and_searcher_is_not_constructed(tmp_path):
    missing = tmp_path / "missing.db"
    constructed = []

    def factory(*args):
        constructed.append(args)
        raise AssertionError("factory não deveria ser chamada")

    with pytest.raises(FileNotFoundError, match="não encontrado"):
        with HadesAdapter(
            HadesSource("missing", missing), searcher_factory=factory
        ):
            pass

    assert not missing.exists()
    assert constructed == []


def test_schema_validation_failure_closes_sqlite_connection(tmp_path):
    db = tmp_path / "incompatible.db"
    db.touch()
    instances = []

    def factory(path, dictionary):
        instance = TrackingSearcher(path, dictionary)
        instances.append(instance)
        return instance

    with pytest.raises(sqlite3.OperationalError):
        with HadesAdapter(
            HadesSource("invalid", db), searcher_factory=factory
        ):
            pass

    assert len(instances) == 1
    assert instances[0].closed is True
    with pytest.raises(sqlite3.ProgrammingError):
        instances[0].conn.execute("SELECT 1")


def test_search_exception_still_closes_connection_on_context_exit(tmp_path):
    db = tmp_path / "valid.db"
    _valid_hades(db)
    instances = []

    def factory(path, dictionary):
        instance = TrackingSearcher(path, dictionary)
        instance.rows = RuntimeError("falha simulada na busca")
        instances.append(instance)
        return instance

    with pytest.raises(RuntimeError, match="falha simulada"):
        with HadesAdapter(
            HadesSource("valid", db), searcher_factory=factory
        ) as adapter:
            adapter.search("Python", 5)

    assert instances[0].closed is True


def test_close_is_idempotent_and_search_after_close_is_rejected(tmp_path):
    db = tmp_path / "valid.db"
    _valid_hades(db)
    instances = []

    def factory(path, dictionary):
        instance = TrackingSearcher(path, dictionary)
        instances.append(instance)
        return instance

    adapter = HadesAdapter(
        HadesSource("valid", db), searcher_factory=factory
    )
    adapter.__enter__()
    adapter.close()
    adapter.close()

    assert instances[0].closed is True
    with pytest.raises(RuntimeError, match="precisa estar aberto"):
        adapter.search("Python", 5)


def test_adapter_result_obeys_public_identity_contract(tmp_path):
    db = tmp_path / "valid.db"
    _valid_hades(db)
    instances = []

    def factory(path, dictionary):
        instance = TrackingSearcher(path, dictionary)
        instance.rows = [{
            "id": 42,
            "path": "wiki/python",
            "title": "Python",
            "snippet": "Python snippet",
            "rank": -3.5,
        }]
        instances.append(instance)
        return instance

    with HadesAdapter(
        HadesSource("archive_a", db), searcher_factory=factory
    ) as adapter:
        results = adapter.search("Python", 10)

    assert len(results) == 1
    result = results[0]
    assert isinstance(result, SearchResult)
    assert result.source_id == "archive_a"
    assert result.record_id == 42
    assert result.source_refs == (SourceRef("archive_a", 42),)
    assert result.raw_score == -3.5
    assert result.path == "wiki/python"
    assert result.title == "Python"
    assert instances[0].closed is True


def test_adapter_enables_strict_fts_errors_for_nexus_searcher(tmp_path):
    db = tmp_path / "valid.db"
    _valid_hades(db)
    instances = []

    def factory(path, dictionary):
        instance = TrackingSearcher(path, dictionary)
        instances.append(instance)
        return instance

    with HadesAdapter(
        HadesSource("strict", db), searcher_factory=factory
    ):
        assert instances[0].raise_search_errors is True


def test_nexus_searcher_strict_mode_propagates_fts_operational_error():
    from src.houses.thoth_engine.searcher import NexusSearcher

    class BrokenConnection:
        def execute(self, *_args):
            raise sqlite3.OperationalError("fts index unavailable")

    searcher = NexusSearcher.__new__(NexusSearcher)
    searcher.conn = BrokenConnection()
    searcher.raise_search_errors = True

    with pytest.raises(sqlite3.OperationalError, match="fts index unavailable"):
        searcher.search("Python", limit=5)


def test_nexus_searcher_default_mode_preserves_legacy_empty_result(capsys):
    from src.houses.thoth_engine.searcher import NexusSearcher

    class BrokenConnection:
        def execute(self, *_args):
            raise sqlite3.OperationalError("fts index unavailable")

    searcher = NexusSearcher.__new__(NexusSearcher)
    searcher.conn = BrokenConnection()
    searcher.raise_search_errors = False

    assert searcher.search("Python", limit=5) == []
    assert "fts index unavailable" in capsys.readouterr().out
