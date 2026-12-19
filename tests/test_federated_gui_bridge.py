"""Contract tests for translating federated hits into Benzaiten result payloads."""
from types import SimpleNamespace

import pytest

from src.houses.benzaiten_gui.federated_bridge import (
    ID_SPACE,
    serialize_gui_results,
)
from src.houses.thoth_engine.federated import SearchResult, SourceRef
from src.houses.thoth_engine.federated.models import FederatedSearchResponse


SOURCE_MAP = {
    "primary": (0, "primary"),
    "secondary": (1, "secondary"),
}


def encode_id(bank, record_id):
    return bank * ID_SPACE + record_id


def label(stem):
    return {"primary": "Química", "secondary": "Computação"}[stem]


def response(*results):
    return FederatedSearchResponse("Python", tuple(results), (), 2)


def hit(source, record_id, *, refs=None, score=0.02, raw_score=-1.5):
    return SearchResult(
        source_id=source,
        record_id=record_id,
        title="Python",
        path="A/Python",
        snippet="Python snippet",
        raw_score=raw_score,
        score=score,
        source_refs=tuple(refs if refs is not None else [SourceRef(source, record_id)]),
        raw_size=4096,
    )


def serialize(payload):
    return serialize_gui_results(
        payload,
        SOURCE_MAP,
        encode_id=encode_id,
        label_for_source=label,
    )


def test_gui_payload_routes_canonical_result_to_its_origin_database():
    result = serialize(response(hit("secondary", 91)))[0]

    assert result["id"] == ID_SPACE + 91
    assert result["ref"] == 91
    assert result["db"] == "secondary"
    assert result["cat"] == "Computação"
    assert result["title"] == "Python"
    assert result["path"] == "A/Python"
    assert result["snippet"] == "Python snippet"
    assert result["raw_size"] == 4096


def test_gui_payload_preserves_all_refs_for_a_deduplicated_result():
    result = serialize(response(hit(
        "primary",
        7,
        refs=[SourceRef("primary", 7), SourceRef("secondary", 91)],
        score=0.04,
    )))[0]

    assert result["id"] == 7
    assert result["source_refs"] == [
        {"source_id": "primary", "record_id": 7, "db": "primary", "id": 7},
        {
            "source_id": "secondary",
            "record_id": 91,
            "db": "secondary",
            "id": ID_SPACE + 91,
        },
    ]
    assert result["rank"] == pytest.approx(0.04)
    assert result["score"] == pytest.approx(0.04)
    assert result["raw_score"] == pytest.approx(-1.5)


def test_gui_payload_keeps_independent_results_and_order():
    payload = response(
        hit("secondary", 91, score=0.04),
        hit("primary", 7, score=0.03),
    )

    results = serialize(payload)

    assert [item["id"] for item in results] == [ID_SPACE + 91, 7]
    assert [item["db"] for item in results] == ["secondary", "primary"]


def test_gui_payload_rejects_unknown_source():
    with pytest.raises(ValueError, match="fonte federada"):
        serialize(response(hit("missing", 1)))


@pytest.mark.parametrize("record_id", [-1, ID_SPACE])
def test_gui_payload_rejects_ids_that_would_collide_between_banks(record_id):
    with pytest.raises(ValueError, match="fora do espaço"):
        serialize(response(hit("primary", record_id)))


def test_gui_payload_requires_canonical_source_reference():
    with pytest.raises(ValueError, match="referência canônica"):
        serialize(response(hit(
            "primary",
            7,
            refs=[SourceRef("secondary", 91)],
        )))


def test_gui_payload_rejects_unknown_merged_reference():
    with pytest.raises(ValueError, match="referência federada"):
        serialize(response(hit(
            "primary",
            7,
            refs=[SourceRef("primary", 7), SourceRef("unmapped", 8)],
        )))
