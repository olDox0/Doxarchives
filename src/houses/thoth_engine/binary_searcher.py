# src/houses/thoth_engine/binary_searcher.py
# -*- coding: utf-8 -*-
"""
BinarySearcher — High-performance binary search lookup.
Compliance: PASC 6.4 (Well-Processing), ADR-001 (Binary Search), PASC 6.6.
Adaptado do Doxarchives para o Thotharchive.
"""
import struct
import os
import re
import sqlite3
import zstandard as zstd

from pathlib import Path
from utils.doxcolors import Fore, Style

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

class BinarySearcher:
    """
    Look up terms in the static binary index and retrieve data from SQLite.
    """
    def __init__(self, index_dir: str, db_path: str, dict_path: str = None):
        self.index_dir = Path(index_dir)
        self.vocab_path = self.index_dir / "vocab.bin"
        self.postings_path = self.index_dir / "postings.bin"
        self.db_path = db_path
        self.entry_size = 40
        
        # 🔥 NOVO: Carrega dicionário Zstd se existir
        if dict_path is None:
            dict_path = str(Path(db_path).parent / "thoth_dictionary.zdict")
        
        if Path(dict_path).exists():
            with open(dict_path, 'rb') as f:
                dict_content = f.read()
            dict_obj = zstd.ZstdCompressionDict(dict_content)
            self.dctx = zstd.ZstdDecompressor(dict_data=dict_obj)
        else:
            self.dctx = zstd.ZstdDecompressor()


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

    def search(self, query: str, limit: int = 10):
        """
        Main search method: Binary search + SQLite retrieval.
        Returns list of {id, title, snippet, path}.
        """
        import sqlite3
        import zstandard as zstd
        
        # 1. Binary search no vocab.bin
        result = self.find_term(query)
        if not result:
            return []
        
        offset, count = result
        
        # 2. Recupera os doc_ids do postings.bin
        doc_ids = self.get_doc_ids(offset, count)
        if not doc_ids:
            return []
        
        # 3. Busca os artigos no SQLite
        dctx = zstd.ZstdDecompressor()
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        
        results = []
        for doc_id in doc_ids[:limit]:
            row = conn.execute(
                "SELECT id, path, title, compressed_content FROM articles WHERE id = ?",
                (doc_id,)
            ).fetchone()
            
            if row:
                try:
                    content = dctx.decompress(row['compressed_content']).decode('utf-8')
                    snippet = self.create_elegant_snippet(content, query)
                    
                    results.append({
                        'id': row['id'],
                        'path': row['path'],
                        'title': row['title'] or 'Sem Título',
                        'snippet': snippet,
                        'content': content
                    })
                except Exception:
                    continue
        
        conn.close()
        return results