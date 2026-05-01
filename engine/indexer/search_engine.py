# -*- coding: utf-8 -*-
# engine/indexer/search_engine.py
"""
SearchEngine — High-performance binary search lookup.
Compliance: PASC 6.4 (Well-Processing), ADR-001 (Binary Search), PASC 6.6.
"""
import struct
import os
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
        """
        Performs Binary Search on vocab.bin (O(log N)).
        Compliance: PASC 6.9 (Well-Loops).
        """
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
                current_id += delta # Reverse Delta Encoding
                doc_ids.append(current_id)
        return doc_ids

    def retrieve_results(self, doc_ids: list):
        """
        Fetches metadata and snippets from SQLite knowledge.db.
        Compliance: PASC 6.13 (Compression Handling).
        """
        import sqlite3
        import zstandard as zstd # PASC 6.6 Localized
        
        if not doc_ids: return []
        
        results = []
        dctx = zstd.ZstdDecompressor()
        
        conn = sqlite3.connect(self.db_path)
        # PASC 8.20: Use SQLite as a fast blob-store
        placeholders = ', '.join(['?'] * len(doc_ids))
        query = f"SELECT id, title, prose FROM articles WHERE id IN ({placeholders})"
        
        cursor = conn.execute(query, doc_ids)
        for row in cursor:
            doc_id, title, compressed_prose = row
            # Decompress prose for display
            prose = dctx.decompress(compressed_prose).decode('utf-8', errors='ignore')
            
            results.append({
                'id': doc_id,
                'title': title,
                'snippet': prose[:200] + "..." # PASC 8.10 (Readability)
            })
            
        conn.close()
        return results

    def search(self, query: str):
        """Main search entry point."""
        # Simple single-word search for now
        meta = self.find_term(query)
        if not meta:
            return []
        
        offset, count = meta
        doc_ids = self.get_doc_ids(offset, count)
        return self.retrieve_results(doc_ids)