"""Rank fusion helpers. Raw BM25 values from different corpora are not comparable."""
from collections import defaultdict
from dataclasses import replace
from heapq import nsmallest
from typing import Iterable, List

from .models import SearchResult


def _identity(result: SearchResult):
    # Hades path is the strongest stable cross-database article identity available.
    path = result.path.strip().replace("\\", "/").casefold()
    title = result.title.strip().casefold()
    # Missing paths are not reliable cross-source identifiers.
    return (path, title) if path else (f"@{result.source_id}:{result.record_id}", title)


def reciprocal_rank_fusion(
    rankings: Iterable[Iterable[SearchResult]], *, k: int = 60, limit: int = 10
) -> List[SearchResult]:
    if k <= 0:
        raise ValueError("k deve ser maior que zero")
    if limit < 0:
        raise ValueError("limit não pode ser negativo")

    fused = {}
    refs = defaultdict(list)
    for ranking in rankings:
        seen_in_source = set()
        for rank, item in enumerate(ranking, start=1):
            key = _identity(item)
            if key in seen_in_source:
                continue
            seen_in_source.add(key)
            contribution = 1.0 / (k + rank)
            if key not in fused:
                fused[key] = [item, contribution]
            else:
                fused[key][1] += contribution
            refs[key].extend(ref for ref in item.source_refs if ref not in refs[key])

    # Select only the requested top-k; nsmallest preserves input order for ties.
    ordered = nsmallest(
        limit,
        fused.items(),
        key=lambda pair: (
            -pair[1][1],
            pair[1][0].title.casefold(),
            pair[1][0].path.casefold(),
        ),
    )
    return [
        replace(value[0], score=value[1], source_refs=tuple(refs[key]))
        for key, value in ordered[:limit]
    ]
