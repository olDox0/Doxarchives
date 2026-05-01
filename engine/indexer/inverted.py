# -*- coding: utf-8 -*-
# engine/indexer/inverted.py
"""
InvertedIndexBuilder — Static Binary Index Generator.
Format: Vocab (Fixed-width) + Postings (Varint/Delta Encoded).
Compliance: PASC 6.4, PASC 6.14, ADR-001.
"""
import struct
from pathlib import Path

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
        # term -> list of doc_ids
        self.index = {}

    def add_document(self, doc_id: int, tokens: list):
        """Adds document tokens to the temporary in-memory map (PASC 6.14)."""
        for token in tokens:
            if token not in self.index:
                self.index[token] = []
            # Prevent duplicate IDs for the same term in one document
            if not self.index[token] or self.index[token][-1] != doc_id:
                self.index[token].append(doc_id)

    def write(self, output_dir: str):
        """
        Consolidates the index into binary files (PASC 8.13).
        - vocab.bin: [32b term][4b offset][4b count] -> Fixed width for Binary Search.
        - postings.bin: [varint doc_id_deltas...] -> Highly compressed list.
        """
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        
        vocab_path = out_path / "vocab.bin"
        postings_path = out_path / "postings.bin"
        
        # Sort terms alphabetically for Binary Search (PASC 6.9)
        sorted_terms = sorted(self.index.keys())
        
        with open(vocab_path, "wb") as f_voc, open(postings_path, "wb") as f_pst:
            for term in sorted_terms:
                doc_ids = sorted(self.index[term])
                count = len(doc_ids)
                offset = f_pst.tell()
                
                # 1. Delta Encoding + Varint (Well-Processing PASC 6.4)
                # Instead of [10, 12, 15], we store [10, 2, 3]
                last_id = 0
                compressed_data = bytearray()
                for current_id in doc_ids:
                    delta = current_id - last_id
                    compressed_data.extend(encode_varint(delta))
                    last_id = current_id
                
                f_pst.write(compressed_data)
                
                # 2. Write Vocab Entry (Fixed 40 bytes)
                # Term (32 chars) | Offset (4 bytes) | Count (4 bytes)
                term_bytes = term.encode('utf-8')[:31].ljust(32, b'\x00')
                f_voc.write(struct.pack("<32sII", term_bytes, offset, count))
                
        # PASC 6.14: Clear memory after write
        self.index.clear()
        print(f"✅ [INDEX] Created {len(sorted_terms)} terms in {vocab_path.name}")