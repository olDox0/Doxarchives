"""Integration tests for the federated Benzaiten search handler."""
import sys
import types

import pytest

_core_stub = types.ModuleType("src.houses.benzaiten_gui.core")
_core_stub.BenzaitenWindow = type("BenzaitenWindow", (), {})
_core_stub.DXGUI_ORIGIN = "test-stub"
sys.modules["src.houses.benzaiten_gui.core"] = _core_stub

from src.houses.thoth_engine.federated.gui_bridge import ID_SPACE
from src.houses.benzaiten_gui.thoth_window import ThothWindow
from src.houses.thoth_engine.federated import SearchResult, SourceRef
from src.houses.thoth_engine.federated.models import FederatedSearchResponse


class FakeEngine:
    def __init__(self, response, sources=()):
        self.response = response
        self.sources = tuple(sources)
        self.calls = []

    def search(self, query, *, limit):
        self.calls.append((query, limit))
        return self.response


def make_window(engine):
    window = ThothWindow.__new__(ThothWindow)
    window._federated_engine = engine
    window._federated_source_map = {
        "gui:0:primary": (0, "primary"),
        "gui:1:secondary": (1, "secondary"),
    }
    window._sets = [
        ("primary", {"search": lambda payload: {"suggestions": ["Python", "Programming"]}}),
        ("secondary", {"search": lambda payload: {"suggestions": ["python", "Algorithms"]}}),
    ]
    return window


def test_gui_search_calls_federated_engine_and_returns_routable_result():
    hit = SearchResult(
        source_id="gui:1:secondary",
        record_id=91,
        title="Python",
        path="A/Python",
        snippet="Python snippet",
        score=0.03,
        source_refs=(SourceRef("gui:1:secondary", 91),),
        raw_size=4096,
    )
    engine = FakeEngine(FederatedSearchResponse("Python", (hit,), (), 2))
    window = make_window(engine)

    result = window._h_search({"query": "Python", "limit": 12})

    assert engine.calls == [("Python", 12)]
    assert result["results"][0]["id"] == ID_SPACE + 91
    assert result["results"][0]["db"] == "secondary"
    assert result["results"][0]["ref"] == 91


def test_gui_search_reports_partial_source_failures_without_discarding_hits():
    hit = SearchResult(
        source_id="gui:0:primary",
        record_id=7,
        title="Python",
        path="A/Python",
        snippet="Python snippet",
        score=0.02,
        source_refs=(SourceRef("gui:0:primary", 7),),
    )
    from src.houses.thoth_engine.federated import SourceFailure
    response = FederatedSearchResponse(
        "Python", (hit,), (SourceFailure("gui:1:secondary", "OSError: offline"),), 2
    )
    window = make_window(FakeEngine(response))

    result = window._h_search({"query": "Python"})

    assert len(result["results"]) == 1
    assert "secondary" in result["notice"]
    assert "offline" in result["notice"]


def test_gui_search_keeps_existing_suggestions_for_zero_hits():
    engine = FakeEngine(FederatedSearchResponse("no-hit", (), (), 2))
    window = make_window(engine)

    result = window._h_search({"query": "no-hit"})

    assert result["results"] == []
    assert result["suggestions"] == ["Python", "Programming", "Algorithms"]


def test_gui_search_can_scope_to_one_database(monkeypatch):
    import src.houses.benzaiten_gui.thoth_window as window_module
    from src.houses.thoth_engine.federated import HadesSource

    hit = SearchResult(
        source_id="gui:1:secondary",
        record_id=91,
        title="Python",
        path="A/Python",
        snippet="Python snippet",
        score=0.03,
        source_refs=(SourceRef("gui:1:secondary", 91),),
    )
    sources = [
        HadesSource("gui:0:primary", "primary.db"),
        HadesSource("gui:1:secondary", "secondary.db"),
    ]
    engine = FakeEngine(FederatedSearchResponse("Python", (hit,), (), 1), sources)
    created = []

    def engine_factory(selected_sources):
        created.append(tuple(selected_sources))
        return engine

    monkeypatch.setattr(window_module, "FederatedEngine", engine_factory)
    window = make_window(engine)

    result = window._h_search({"query": "Python", "db": "secondary"})

    assert len(result["results"]) == 1
    assert result["results"][0]["db"] == "secondary"
    assert engine.calls == [("Python", 20)]
    assert [source.source_id for source in created[0]] == ["gui:1:secondary"]


def test_gui_search_rejects_unknown_database_filter():
    window = make_window(FakeEngine(FederatedSearchResponse("x", (), (), 0)))

    result = window._h_search({"query": "x", "db": "missing"})

    assert result == {"results": [], "notice": "Banco não encontrado: missing"}


def test_gui_article_rejects_invalid_bank_instead_of_clamping_to_last():
    window = ThothWindow.__new__(ThothWindow)
    window._sets = [("primary", {"get_article": lambda payload: pytest.fail("must not read")})]

    result = window._h_get_article({"id": 2 * ID_SPACE + 7})

    assert result["title"] == "Identificador de banco inválido"


def test_dictionary_resolution_prefers_database_local_dictionary(tmp_path):
    db_dir = tmp_path / "archive"
    dict_dir = db_dir / "dicts"
    dict_dir.mkdir(parents=True)
    (db_dir / "z-last.zdict").write_bytes(b"last")
    (db_dir / "a-first.zdict").write_bytes(b"first")
    (dict_dir / "nested.zdict").write_bytes(b"nested")

    resolved = ThothWindow._resolve_dict_path(db_dir / "hades.db")

    assert resolved == str(db_dir / "a-first.zdict")
    assert ThothWindow._resolve_dict_path(
        db_dir / "hades.db", tmp_path / "explicit.zdict"
    ) == str(tmp_path / "explicit.zdict")


def test_gui_search_preserves_demo_fallback_only_when_all_sources_fail():
    from src.houses.thoth_engine.federated import SourceFailure

    failures = (
        SourceFailure("gui:0:primary", "FileNotFoundError: missing"),
        SourceFailure("gui:1:secondary", "FileNotFoundError: missing"),
    )
    engine = FakeEngine(FederatedSearchResponse("oxide", (), failures, 2))
    window = make_window(engine)
    window._sets[0][1]["search"] = lambda payload: {
        "results": [{
            "id": 8335,
            "title": "Oxide",
            "path": "demo/oxide",
            "snippet": "Demo result",
            "raw_size": 123,
        }]
    }

    result = window._h_search({"query": "oxide"})

    assert len(result["results"]) == 1
    assert result["results"][0]["id"] == 8335
    assert result["results"][0]["db"] == "primary"
    assert result["results"][0]["title"] == "Oxide"
    assert "fonte(s) com falha" in result["notice"]


def test_gui_search_does_not_mix_demo_results_when_any_hades_source_is_valid():
    from src.houses.thoth_engine.federated import SourceFailure

    response = FederatedSearchResponse(
        "oxide", (), (SourceFailure("gui:1:secondary", "offline"),), 2
    )
    window = make_window(FakeEngine(response))
    window._sets[0][1]["search"] = lambda payload: {
        "results": [{"id": 8335, "title": "Demo", "snippet": "demo"}]
    }

    result = window._h_search({"query": "oxide"})

    assert result["results"] == []
