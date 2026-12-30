"""Sequential federated search across explicitly configured Hades sources."""
from typing import Callable, Iterable, Optional

from .hades_adapter import HadesAdapter
from .models import FederatedSearchResponse, HadesSource, SourceFailure
from .ranking import reciprocal_rank_fusion


class FederatedEngine:
    def __init__(
        self,
        sources: Iterable[HadesSource],
        *,
        adapter_factory: Optional[Callable] = None,
        rrf_k: int = 60,
    ):
        self.sources = tuple(source for source in sources if source.enabled)
        ids = [source.source_id for source in self.sources]
        if len(ids) != len(set(ids)):
            raise ValueError("source_id deve ser único entre as fontes habilitadas")
        if rrf_k <= 0:
            raise ValueError("rrf_k deve ser maior que zero")
        self.adapter_factory = adapter_factory or HadesAdapter
        self.rrf_k = rrf_k

    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        per_source_limit: Optional[int] = None,
    ) -> FederatedSearchResponse:
        query = str(query or "").strip()
        if limit < 0:
            raise ValueError("limit não pode ser negativo")
        if not query or limit == 0:
            return FederatedSearchResponse(query, (), (), 0)

        source_limit = per_source_limit if per_source_limit is not None else limit
        if source_limit <= 0:
            raise ValueError("per_source_limit deve ser maior que zero")

        rankings, failures = [], []
        queried = 0
        for source in self.sources:
            queried += 1
            try:
                adapter = self.adapter_factory(source)
                with adapter:
                    rankings.append(adapter.search(query, source_limit))
            except Exception as exc:
                failures.append(
                    SourceFailure(source.source_id, f"{type(exc).__name__}: {exc}")
                )

        results = reciprocal_rank_fusion(rankings, k=self.rrf_k, limit=limit)
        return FederatedSearchResponse(query, tuple(results), tuple(failures), queried)
