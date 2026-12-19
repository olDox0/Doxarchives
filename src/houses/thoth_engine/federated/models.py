"""Typed models for federated Hades search."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Tuple, Union

PathLike = Union[str, Path]


@dataclass(frozen=True)
class HadesSource:
    source_id: str
    db_path: PathLike
    dict_path: Optional[PathLike] = None
    enabled: bool = True

    def __post_init__(self):
        if not self.source_id or not self.source_id.strip():
            raise ValueError("source_id não pode ser vazio")
        if not str(self.db_path).strip():
            raise ValueError("db_path não pode ser vazio")


@dataclass(frozen=True)
class SourceRef:
    source_id: str
    record_id: int


@dataclass(frozen=True)
class SearchResult:
    source_id: str
    record_id: int
    title: str
    path: str
    snippet: str
    raw_score: Optional[float] = None
    score: float = 0.0
    source_refs: Tuple[SourceRef, ...] = field(default_factory=tuple)
    raw_size: Optional[int] = None


@dataclass(frozen=True)
class SourceFailure:
    source_id: str
    error: str


@dataclass(frozen=True)
class FederatedSearchResponse:
    query: str
    results: Tuple[SearchResult, ...]
    failures: Tuple[SourceFailure, ...]
    sources_queried: int
