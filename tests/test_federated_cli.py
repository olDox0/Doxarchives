"""CLI tests for single and federated Hades search."""
from click.testing import CliRunner

import src.houses.thoth_engine.federated as federated
from src.houses.thoth_engine.federated import SearchResult, SourceRef
from src.houses.thoth_engine.federated.models import FederatedSearchResponse

from thoth_cli import cli


class FakeEngine:
    instances = []
    response = FederatedSearchResponse("Python", (), (), 0)

    def __init__(self, sources):
        self.sources = tuple(sources)
        self.__class__.instances.append(self)

    def search(self, query, *, limit):
        self.query = query
        self.limit = limit
        return self.response


def test_cli_search_preserves_single_db_usage(monkeypatch):
    FakeEngine.instances = []
    FakeEngine.response = FederatedSearchResponse("Python", (), (), 1)
    monkeypatch.setattr(federated, "FederatedEngine", FakeEngine)

    result = CliRunner().invoke(cli, ["search", "Python", "--db", "archive.db"])

    assert result.exit_code == 0
    assert len(FakeEngine.instances) == 1
    source = FakeEngine.instances[0].sources[0]
    assert source.db_path == "archive.db"
    assert FakeEngine.instances[0].query == "Python"


def test_cli_search_accepts_multiple_databases_and_per_source_dictionaries(monkeypatch):
    FakeEngine.instances = []
    FakeEngine.response = FederatedSearchResponse("Python", (), (), 2)
    monkeypatch.setattr(federated, "FederatedEngine", FakeEngine)

    result = CliRunner().invoke(cli, [
        "search", "Python",
        "--db", "first/one.db",
        "--db", "second/two.db",
        "--dict", "first/one.zdict",
        "--dict", "second/two.zdict",
        "--limit", "7",
    ])

    assert result.exit_code == 0, result.output
    sources = FakeEngine.instances[0].sources
    assert [source.db_path for source in sources] == ["first/one.db", "second/two.db"]
    assert [source.dict_path for source in sources] == [
        "first/one.zdict", "second/two.zdict"
    ]
    assert FakeEngine.instances[0].limit == 7


def test_cli_search_allows_one_shared_dictionary(monkeypatch):
    FakeEngine.instances = []
    FakeEngine.response = FederatedSearchResponse("Python", (), (), 2)
    monkeypatch.setattr(federated, "FederatedEngine", FakeEngine)

    result = CliRunner().invoke(cli, [
        "search", "Python", "--db", "one.db", "--db", "two.db",
        "--dict", "shared.zdict",
    ])

    assert result.exit_code == 0
    assert [source.dict_path for source in FakeEngine.instances[0].sources] == [
        "shared.zdict", "shared.zdict"
    ]


def test_cli_search_rejects_mismatched_dictionary_count(monkeypatch):
    FakeEngine.instances = []
    monkeypatch.setattr(federated, "FederatedEngine", FakeEngine)

    result = CliRunner().invoke(cli, [
        "search", "Python", "--db", "one.db", "--db", "two.db",
        "--dict", "one.zdict", "--dict", "two.zdict", "--dict", "three.zdict",
    ])

    assert result.exit_code != 0
    assert "um --dict por --db" in result.output
    assert FakeEngine.instances == []


def test_cli_search_displays_partial_hits_and_source_failures(monkeypatch):
    FakeEngine.instances = []
    hit = SearchResult(
        "0:one", 7, "Python", "A/Python", "Python snippet",
        score=0.02, source_refs=(SourceRef("0:one", 7),),
    )
    from src.houses.thoth_engine.federated import SourceFailure
    FakeEngine.response = FederatedSearchResponse(
        "Python", (hit,), (SourceFailure("1:two", "OSError: offline"),), 2
    )
    monkeypatch.setattr(federated, "FederatedEngine", FakeEngine)

    result = CliRunner().invoke(cli, [
        "search", "Python", "--db", "one.db", "--db", "two.db"
    ])

    assert result.exit_code == 0
    assert "1 resultado(s) federado(s)" in result.output
    assert "offline" in result.output
    assert "0:one#7" in result.output
