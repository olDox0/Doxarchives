"""Adapter from one Hades SQLite database to the federated result model."""
from pathlib import Path
from typing import Callable, Optional

from .models import HadesSource, SearchResult, SourceRef


class HadesAdapter:
    def __init__(self, source: HadesSource, searcher_factory: Optional[Callable] = None):
        self.source = source
        if searcher_factory is None:
            from src.houses.thoth_engine.searcher import NexusSearcher
            searcher_factory = NexusSearcher
        self._searcher_factory = searcher_factory
        self._searcher = None

    def __enter__(self):
        db_path = Path(self.source.db_path)
        # sqlite3.connect() creates a new empty file for a missing path.
        # Reject it before constructing NexusSearcher so a failed source check
        # can never mutate the user's collection.
        if not db_path.is_file():
            raise FileNotFoundError(f"Banco Hades não encontrado: {db_path}")

        # Empty string deliberately disables NexusSearcher's implicit dictionary scan.
        dict_path = str(self.source.dict_path) if self.source.dict_path else ""
        if dict_path and not Path(dict_path).is_file():
            raise FileNotFoundError(f"Dicionário Zstandard não encontrado: {dict_path}")
        self._searcher = self._searcher_factory(str(db_path), dict_path)
        # FederatedEngine must distinguish a broken FTS query from a genuine
        # zero-hit result; standalone NexusSearcher keeps its legacy behavior.
        if hasattr(self._searcher, "raise_search_errors"):
            self._searcher.raise_search_errors = True

        if hasattr(self._searcher, "tolerate_decompression_errors"):
            self._searcher.tolerate_decompression_errors = True
        try:
            # Fail early for incompatible/empty SQLite files instead of silently reporting no hits.
            self._searcher.conn.execute("SELECT 1 FROM articles_fts LIMIT 0")
            self._searcher.conn.execute(
                "SELECT id, path, title, compressed_content, raw_size FROM articles LIMIT 0"
            )
        except Exception:
            self.close()
            raise
        return self

    def search(self, query: str, limit: int):
        if self._searcher is None:
            raise RuntimeError("HadesAdapter precisa estar aberto")
        rows = self._searcher.search(query, limit=limit)
        results = []
        for row in rows:
            raw_score = row.get("rank")
            record_id = int(row["id"])
            raw_size = row.get("raw_size")
            results.append(SearchResult(
                source_id=self.source.source_id,
                record_id=record_id,
                title=str(row.get("title") or "Sem título"),
                path=str(row.get("path") or ""),
                snippet=str(row.get("snippet") or ""),
                raw_score=float(raw_score) if raw_score is not None else None,
                source_refs=(SourceRef(self.source.source_id, record_id),),
                raw_size=int(raw_size) if raw_size is not None else None,
            ))
        return results

    def close(self):
        if self._searcher is not None:
            searcher, self._searcher = self._searcher, None
            searcher.close()

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False
