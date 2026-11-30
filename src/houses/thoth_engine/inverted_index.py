# src/houses/thoth_engine/inverted_index.py
# -*- coding: utf-8 -*-
"""
InvertedIndexBuilder — Static Binary Index Generator.
Format: Vocab (Fixed-width) + Postings (Varint/Delta Encoded).
Compliance: PASC 6.4, PASC 6.14, ADR-001.
Adaptado do Doxarchives para o Thotharchive.
"""
import struct
import time
from pathlib import Path
from utils.doxcolors import Fore, Style

def encode_varint(n: int) -> bytearray:
    """Encodes an integer into variable-length bytes (7 bits per byte)."""
    buf = bytearray()
    while n >= 0x80:
        buf.append((n & 0x7F) | 0x80)
        n >>= 7
    buf.append(n)
    return buf

class InvertedIndexBuilder:
    """
    Builds an optimized on-disk search index.
    Designed for O(log N) lookup without loading the whole index into RAM.
    """
    def __init__(self):
        self.index = {}

    def add_document(self, doc_id: int, tokens: list):
        """Adds document tokens to the temporary in-memory map (PASC 6.14)."""
        for token in tokens:
            if token not in self.index:
                self.index[token] = []
            if not self.index[token] or self.index[token][-1] != doc_id:
                self.index[token].append(doc_id)

    def write(self, output_dir: str):
        """
        Consolidates the index into binary files (PASC 8.13).
        - vocab.bin: [32b term][4b offset][4b count] -> Fixed width for Binary Search.
        - postings.bin: [varint doc_id_deltas...] -> Highly compressed list.
        """
        t0 = time.perf_counter()
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        
        vocab_path = out_path / "vocab.bin"
        postings_path = out_path / "postings.bin"
        
        sorted_terms = sorted(self.index.keys())
        
        with open(vocab_path, "wb") as f_voc, open(postings_path, "wb") as f_pst:
            for term in sorted_terms:
                doc_ids = sorted(self.index[term])
                count = len(doc_ids)
                offset = f_pst.tell()
                
                # Delta encoding + varint compression
                last_id = 0
                compressed_data = bytearray()
                for current_id in doc_ids:
                    delta = current_id - last_id
                    compressed_data.extend(encode_varint(delta))
                    last_id = current_id
                
                f_pst.write(compressed_data)
                
                # Fixed-width vocab entry: 32 bytes term + 4 bytes offset + 4 bytes count
                term_bytes = term.encode('utf-8')[:31].ljust(32, b'\x00')
                f_voc.write(struct.pack("<32sII", term_bytes, offset, count))
        
        self.index.clear()
        
        duration = time.perf_counter() - t0
        print(f"{Fore.GREEN}✅ [INDEX] {len(sorted_terms)} termos gravados em {duration:.2f}s{Style.RESET_ALL}")
        print(f"   📦 vocab.bin    : {vocab_path.stat().st_size / 1024:.1f} KB")
        print(f"   📦 postings.bin : {postings_path.stat().st_size / 1024:.1f} KB")