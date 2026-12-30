# src/houses/thoth_engine/searcher.py
# -*- coding: utf-8 -*-
"""
NexusSearcher v7.0 — Busca FTS5 enxuta + Snippets via descompressão on-the-fly.
FTS5 indexa apenas título + resumo (300 palavras). O texto completo é
descomprimido sob demanda para gerar snippets precisos.
"""
import sqlite3
import re
from pathlib import Path
import zstandard as zstd
from utils.doxcolors import Fore, Style

_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9À-ÿ_]+")


def _fts_safe(q):
    """Neutraliza a gramática do FTS5: cada palavra vira frase literal."""
    toks = _FTS_TOKEN_RE.findall(q or " ")
    return " ".join('"%s"' % t.replace('"', '""') for t in toks)


class NexusSearcher:
    """Motor de busca com FTS5 enxuto e snippets on-the-fly."""

    def __init__(self, db_path: str, dict_path: str = None):
        self.db_path = db_path
        self.raise_search_errors = False
        self.tolerate_decompression_errors = False
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row

        if dict_path is None:
            parent = Path(db_path).parent
            candidates = sorted(parent.glob("*.zdict"))
            if not candidates:
                candidates = sorted((parent / "dicts").glob("*.zdict"))
            dict_path = str(candidates[0]) if candidates else None

        if dict_path and Path(dict_path).exists():
            with open(dict_path, 'rb') as f:
                dict_obj = zstd.ZstdCompressionDict(f.read())
            self.dctx = zstd.ZstdDecompressor(dict_data=dict_obj)
            self._has_dict = True
        else:
            self.dctx = zstd.ZstdDecompressor()
            self._has_dict = False

    def _create_dynamic_snippet(self, text: str, query: str, window: int = 150) -> str:
        """Gera snippet centralizado no termo de busca."""
        clean_text = re.sub(r'\s+', ' ', text).strip()
        pattern = re.compile(re.escape(query), re.IGNORECASE)
        match = pattern.search(clean_text)
        if not match:
            return clean_text[:200] + "..." if len(clean_text) > 200 else clean_text
        start = max(0, match.start() - window)
        end = min(len(clean_text), match.end() + window)
        snippet = clean_text[start:end]
        if start > 0:
            snippet = "..." + snippet
        if end < len(clean_text):
            snippet = snippet + "..."
        return snippet

    def search(self, query: str, limit: int = 10):
        """Busca no FTS5 e retorna snippets via descompressão on-the-fly."""
        from src.houses.thoth_engine.pattern_codec import decompress as pattern_decompress

        match_q = _fts_safe(query)
        if not match_q:
            return []

        sql = """
            SELECT a.id, a.path, a.title, a.compressed_content, a.raw_size, f.rank
            FROM articles_fts f
            JOIN articles a ON a.id = f.rowid
            WHERE articles_fts MATCH ?
            ORDER BY f.rank
            LIMIT ?
        """
        try:
            cursor = self.conn.execute(sql, (match_q, limit))
        except sqlite3.OperationalError as e:
            if self.raise_search_errors:
                raise
            print(f"{Fore.RED}❌ Erro na busca FTS5: {e}{Style.RESET_ALL}")
            return []

        results = []
        for row in cursor:
            try:
                content = pattern_decompress(row['compressed_content'], self.dctx)
                snippet = self._create_dynamic_snippet(content, query)
            except Exception as e:
                if self.raise_search_errors and not self.tolerate_decompression_errors:
                    raise

                snippet = f"[Erro na descompressão: {e}]"

            results.append({
                'id': row['id'],
                'path': row['path'],
                'title': row['title'] or 'Sem Título',
                'snippet': snippet,
                'raw_size': row['raw_size'],
                'rank': row['rank']
            })
        return results

    def close(self):
        if self.conn:
            self.conn.close()
