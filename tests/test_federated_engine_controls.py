"""Control and boundary tests for FederatedEngine configuration."""
from src.houses.thoth_engine.federated import FederatedEngine, HadesSource, SearchResult, SourceRef


def _result(source, record_id, title):
    return SearchResult(
        source_id=source,
        record_id=record_id,
        title=title,
        path=f"A/{title}",
        snippet=title,
        source_refs=(SourceRef(source, record_id),),
    )


class RecordingAdapter:
    calls = []

    def __init__(self, source):
        self.source = source

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def search(self, query, limit):
        self.calls.append((self.source.source_id, query, limit))
        return [
            _result(self.source.source_id, index, f"{self.source.source_id}-{index}")
            for index in range(1, 5)
        ][:limit]


def test_per_source_limit_is_applied_independently_and_global_limit_after_fusion():
    RecordingAdapter.calls = []
    engine = FederatedEngine(
        [HadesSource("alpha", "alpha.db"), HadesSource("beta", "beta.db")],
        adapter_factory=RecordingAdapter,
    )

    response = engine.search("  Python  ", limit=3, per_source_limit=2)

    assert RecordingAdapter.calls == [
        ("alpha", "Python", 2),
        ("beta", "Python", 2),
    ]
    assert len(response.results) == 3
    assert response.sources_queried == 2
    assert response.failures == ()


def test_disabled_sources_are_not_opened_or_counted():
    RecordingAdapter.calls = []
    engine = FederatedEngine(
        [
            HadesSource("active", "active.db"),
            HadesSource("disabled", "disabled.db", enabled=False),
        ],
        adapter_factory=RecordingAdapter,
    )

    response = engine.search("Python", limit=5)

    assert RecordingAdapter.calls == [("active", "Python", 5)]
    assert response.sources_queried == 1
    assert all(result.source_id == "active" for result in response.results)


def test_zero_global_limit_returns_without_opening_sources():
    RecordingAdapter.calls = []
    engine = FederatedEngine(
        [HadesSource("alpha", "alpha.db")],
        adapter_factory=RecordingAdapter,
    )

    response = engine.search("Python", limit=0)

    assert RecordingAdapter.calls == []
    assert response.sources_queried == 0
    assert response.results == ()
    assert response.failures == ()


def test_invalid_per_source_limit_is_rejected():
    engine = FederatedEngine(
        [HadesSource("alpha", "alpha.db")],
        adapter_factory=RecordingAdapter,
    )

    try:
        engine.search("Python", limit=5, per_source_limit=0)
    except ValueError as exc:
        assert "per_source_limit" in str(exc)
    else:
        raise AssertionError("per_source_limit=0 deveria gerar ValueError")
