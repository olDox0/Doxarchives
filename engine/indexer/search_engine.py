# -*- coding: utf-8 -*-
# engine/indexer/search_engine.py
"""
SearchEngine — High-performance binary search lookup.
Compliance: PASC 6.4 (Well-Processing), ADR-001 (Binary Search), PASC 6.6.
"""
import struct
import os
import re
from pathlib import Path
from tools.io_utils import safe_decode

def decode_varint(f):
    """Reads a variable-length integer from a file stream."""
    res = 0
    shift = 0
    while True:
        b = f.read(1)
        if not b: return None
        byte = ord(b)
        res |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            break
        shift += 7
    return res

class NexusSearcher:
    """
    Look up terms in the static binary index and retrieve data from SQLite.
    """

    def __init__(self, index_dir: str, db_path: str):
        self.index_dir = Path(index_dir)
        self.vocab_path = self.index_dir / "vocab.bin"
        self.postings_path = self.index_dir / "postings.bin"
        self.db_path = db_path
        self.entry_size = 40 # 32 (term) + 4 (offset) + 4 (count)

    def find_term(self, query_term: str):
        """Performs Binary Search on vocab.bin (O(log N))."""
        term = query_term.lower().strip().encode('utf-8')[:31].ljust(32, b'\x00')
        
        if not self.vocab_path.exists():
            return None

        file_size = self.vocab_path.stat().st_size
        num_entries = file_size // self.entry_size
        
        with open(self.vocab_path, "rb") as f:
            low = 0
            high = num_entries - 1
            while low <= high:
                mid = (low + high) // 2
                f.seek(mid * self.entry_size)
                entry = f.read(self.entry_size)
                v_term, v_offset, v_count = struct.unpack("<32sII", entry)
                if v_term == term:
                    return v_offset, v_count
                elif v_term < term:
                    low = mid + 1
                else:
                    high = mid - 1
        return None

    def get_doc_ids(self, offset: int, count: int):
        """Retrieves and decompresses doc_ids from postings.bin."""
        doc_ids = []
        with open(self.postings_path, "rb") as f:
            f.seek(offset)
            current_id = 0
            for _ in range(count):
                delta = decode_varint(f)
                if delta is None: break
                current_id += delta
                doc_ids.append(current_id)
        return doc_ids

    def create_elegant_snippet(self, text, query, window=80):
        """Filtra ruído e centraliza o snippet no termo relevante."""
        # PASC 8.10: Remove frases padrão da Wikipedia que poluem o snippet
        noise = [
            "This article is issued from Wikipedia",
            "The text is available under Creative Commons",
            "Except where otherwise noted",
            "Identifiers CAS Number"
        ]
        for phrase in noise:
            text = text.replace(phrase, "")

        text = ' '.join(text.split())
        match = re.search(re.escape(query), text, re.IGNORECASE)
        
        if not match: return text[:window*2] + "..."

        start = max(0, match.start() - window)
        end = min(len(text), match.end() + window)
        snippet = text[start:end]
        
        if start > 0: snippet = "..." + snippet
        if end < len(text): snippet += "..."
        return snippet

    def find_all_variants(self, query_term: str):
        """Busca binária que coleta TODAS as variações do prefixo (ex: oxid -> oxidation)."""
        term = query_term.lower().strip().encode('utf-8')
        
        if not self.vocab_path.exists(): return {}

        num_entries = self.vocab_path.stat().st_size // self.entry_size
        results_map = {} # doc_id -> frequency_score

        with open(self.vocab_path, "rb") as f:
            # 1. Busca Binária para achar o primeiro match de prefixo
            low, high = 0, num_entries - 1
            start_idx = -1
            
            while low <= high:
                mid = (low + high) // 2
                f.seek(mid * self.entry_size)
                v_term = struct.unpack("<32s", f.read(32))[0].strip(b'\x00')
                
                if v_term.startswith(term):
                    start_idx = mid
                    high = mid - 1 # Continua buscando para trás para achar o INÍCIO da faixa
                elif v_term < term: low = mid + 1
                else: high = mid - 1
            
            if start_idx == -1: return {}

            # 2. Scan Forward para coletar variações (PASC 6.9)
            f.seek(start_idx * self.entry_size)
            for i in range(start_idx, num_entries):
                entry = f.read(self.entry_size)
                if not entry: break
                v_term, v_off, v_cnt = struct.unpack("<32sII", entry)
                v_term = v_term.strip(b'\x00')
                
                if not v_term.startswith(term): break
                
                # Coleta doc_ids desta variação
                ids = self.get_doc_ids(v_off, v_cnt)
                for d_id in ids:
                    # Peso: +10 se for match exato, +1 se for prefixo
                    weight = 10 if v_term == term else 1
                    results_map[d_id] = results_map.get(d_id, 0) + weight
                    
        return results_map



    def retrieve_results(self, doc_ids, query):
        import sqlite3
        import zstandard as zstd
        
        if not doc_ids: return []
        results = []
        dctx = zstd.ZstdDecompressor()
        conn = sqlite3.connect(self.db_path)
        
        target_ids = doc_ids[:10] # Reduzi para 10 para dar espaço visual aos códigos
        placeholders = ', '.join(['?'] * len(target_ids))
        
        # Busca Artigo + Snippets vinculados
        sql = f"SELECT id, title, prose FROM articles WHERE id IN ({placeholders})"
        cursor = conn.execute(sql, target_ids)
        
        for row in cursor:
            doc_id, title, compressed_prose = row
            prose = dctx.decompress(compressed_prose).decode('utf-8', 'ignore')
            
            # Busca códigos deste artigo
            snip_cursor = conn.execute("SELECT language, snippet FROM code_snippets WHERE article_id = ?", (doc_id,))
            snippets = []
            for s_row in snip_cursor:
                lang, c_blob = s_row
                code = dctx.decompress(c_blob).decode('utf-8', 'ignore')
                snippets.append({'lang': lang, 'code': code})

            results.append({
                'id': doc_id,
                'title': title,
                'snippet': self.create_elegant_snippet(prose, query),
                'codes': snippets # Lista de códigos detectados
            })
            
        conn.close()
        return results

    def search(self, query: str):
        # PASC 6.4: Ranking inteligente
        scored_ids = self.find_all_variants(query)
        if not scored_ids: return []
        
        # Ordena doc_ids pelo score (relevância)
        sorted_ids = sorted(scored_ids.items(), key=lambda x: x[1], reverse=True)
        top_ids = [x[0] for x in sorted_ids[:15]]
        
        return self.retrieve_results(top_ids, query)
