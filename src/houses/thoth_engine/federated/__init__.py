"""Federated search public API."""
from .engine import FederatedEngine
from .hades_adapter import HadesAdapter
from .models import (
    FederatedSearchResponse,
    HadesSource,
    SearchResult,
    SourceFailure,
    SourceRef,
)
from .ranking import reciprocal_rank_fusion

__all__ = [
    "FederatedEngine",
    "HadesAdapter",
    "HadesSource",
    "SearchResult",
    "SourceRef",
    "SourceFailure",
    "FederatedSearchResponse",
    "reciprocal_rank_fusion",
]
