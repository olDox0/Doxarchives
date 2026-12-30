# src/houses/zim_searcher/searcher.py
# -*- coding: utf-8 -*-
"""Módulo searcher.py gerado pelo Motor Blitz (Thoth)."""

_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9À-ÿ_]+")

def _fts_safe(q):
    toks = _FTS_TOKEN_RE.findall(q or "")
    return " ".join('"%s"' % t.replace('"', '""') for t in toks)


class NexusSearcher:
    """Orquestrador principal do silo."""

    def __init__(self):
        """Inicializa os recursos e conecta ao Hades."""
        pass

    def query_fts(self, *args, **kwargs):
        """
        ⚡ BLITZ PLACEHOLDER: query_fts
        Implementar lógica de query_fts.
        """
        raise NotImplementedError("Blitz: query_fts pendente de implementação.")

    def rank_results(self, *args, **kwargs):
        """
        ⚡ BLITZ PLACEHOLDER: rank_results
        Implementar lógica de rank_results.
        """
        raise NotImplementedError("Blitz: rank_results pendente de implementação.")

    def search(self, query: str, limit: int = 10):
        """Busca no FTS5 e retorna snippets dinâmicos."""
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
            print(f"{Fore.RED}❌ Erro na busca FTS5: {e}{Style.RESET_ALL}")
            return []
        results = []
        for row in cursor:
            try:
                content = pattern_decompress(row['compressed_content'], self.dctx)
                snippet = self._create_dynamic_snippet(content, query)
            except Exception as e:
                snippet = f"[Erro na descompressão: {e}]"
            results.append({
                'id': row['id'], 'path': row['path'],
                'title': row['title'] or 'Sem Título',
                'snippet': snippet, 'raw_size': row['raw_size'],
                'rank': row['rank'],
            })
        return results
