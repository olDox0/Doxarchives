"""Translate federated search results into Benzaiten's multi-Hades payload."""
from typing import Callable, Mapping, Tuple

from src.houses.thoth_engine.federated.models import FederatedSearchResponse

ID_SPACE = 10_000_000


def serialize_gui_results(
    response: FederatedSearchResponse,
    source_map: Mapping[str, Tuple[int, str]],
    *,
    encode_id: Callable[[int, int], int],
    label_for_source: Callable[[str], str],
):
    """Serialize results while retaining the canonical source and every merged ref.

    source_map maps each engine source_id to (GUI bank index, displayed DB stem).
    The canonical SearchResult source is the article that the existing GUI reader
    will open. Other source_refs remain available for inspection and future routing.
    """
    serialized = []
    for result in response.results:
        if result.source_id not in source_map:
            raise ValueError(f"fonte federada sem banco GUI: {result.source_id}")
        bank, stem = source_map[result.source_id]
        record_id = int(result.record_id)
        if not 0 <= record_id < ID_SPACE:
            raise ValueError(
                f"ID {record_id} fora do espaço reservado por banco (0..{ID_SPACE - 1})"
            )

        refs = []
        canonical_ref_found = False
        for ref in result.source_refs:
            if ref.source_id not in source_map:
                raise ValueError(f"referência federada sem banco GUI: {ref.source_id}")
            ref_bank, ref_stem = source_map[ref.source_id]
            ref_id = int(ref.record_id)
            if not 0 <= ref_id < ID_SPACE:
                raise ValueError(
                    f"ID de referência {ref_id} fora do espaço reservado por banco"
                )
            if ref.source_id == result.source_id and ref_id == record_id:
                canonical_ref_found = True
            refs.append({
                "source_id": ref.source_id,
                "record_id": ref_id,
                "db": ref_stem,
                "id": encode_id(ref_bank, ref_id),
            })
        if not canonical_ref_found:
            raise ValueError("source_refs não contém a referência canônica do resultado")

        serialized.append({
            "id": encode_id(bank, record_id),
            "ref": record_id,
            "db": stem,
            "cat": label_for_source(stem),
            "title": result.title,
            "path": result.path,
            "snippet": result.snippet,
            "raw_size": result.raw_size,
            "rank": result.score,
            "score": result.score,
            "raw_score": result.raw_score,
            "source_refs": refs,
        })
    return serialized
