from src.houses.thoth_engine.federated import (
    SearchResult,
    SourceRef,
    reciprocal_rank_fusion,
)


def _result(source, record_id, title, path, snippet=None):
    return SearchResult(
        source_id=source,
        record_id=record_id,
        title=title,
        path=path,
        snippet=snippet or f"snippet from {source}",
        source_refs=(SourceRef(source, record_id),),
    )


def test_identity_normalizes_path_separators_and_case():
    first = _result("first", 1, "Python", "Wiki" + chr(92) + "Python")
    second = _result("second", 9, "python", "wiki/python")

    results = reciprocal_rank_fusion([[first], [second]])

    assert len(results) == 1
    assert set(results[0].source_refs) == {
        SourceRef("first", 1),
        SourceRef("second", 9),
    }


def test_same_path_with_different_titles_is_not_deduplicated():
    first = _result("first", 1, "Python", "wiki/python")
    second = _result("second", 9, "Python (programming language)", "wiki/python")

    results = reciprocal_rank_fusion([[first], [second]])

    assert len(results) == 2
    assert {result.title for result in results} == {
        "Python",
        "Python (programming language)",
    }


def test_same_title_with_different_paths_is_not_deduplicated():
    first = _result("first", 1, "Python", "wiki/python")
    second = _result("second", 9, "Python", "archive/python")

    results = reciprocal_rank_fusion([[first], [second]])

    assert len(results) == 2
    assert {result.path for result in results} == {
        "wiki/python",
        "archive/python",
    }


def test_duplicate_identity_preserves_all_source_references():
    first = _result("first", 1, "Shared", "wiki/shared", "first version")
    second = _result("second", 9, "Shared", "WIKI" + chr(92) + "SHARED", "second version")

    results = reciprocal_rank_fusion([[first], [second]])

    assert len(results) == 1
    assert len(results[0].source_refs) == 2
    assert {ref.source_id for ref in results[0].source_refs} == {
        "first",
        "second",
    }
