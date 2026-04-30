# -*- coding: utf-8 -*-
import struct
import json
from pathlib import Path
from collections import defaultdict
from engine.processor.native_helper import accel

class InvertedIndexBuilder:
    def __init__(self):
        self.index = defaultdict(list)
        # Stopwords reduzidas para focar em termos técnicos
        self.stop_words = {'the', 'and', 'for', 'com', 'para', 'uma', 'pelo', 'pela', 'dos', 'das'}

    def add_document(self, doc_id, tokens):
        """Indexação resiliente para termos técnicos."""
        # Usamos set() para processar cada palavra única do artigo apenas uma vez
        for t in set(tokens):
            t_low = t.lower()
            length = len(t_low)
            
            # REGRAS NEXUS GOLD:
            # 1. Tamanho razoável (2 a 25 caracteres)
            if 2 <= length <= 25 and t_low not in self.stop_words:
                # 2. ACEITA: Alfanuméricos (letras+números) ou símbolos de programação
                # Isso permite 'python3', 'win32', 'c++', 'c#', etc.
                if any(c.isalnum() for c in t_low) or '+' in t_low or '#' in t_low:
                    self.index[t_low].append(doc_id)

    def write(self, output_dir):
        """Grava o índice binário com Fallback Seguro."""
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        sorted_terms = sorted(self.index.keys())
        vocab_path = output_dir / "vocab.bin"
        postings_path = output_dir / "postings.bin"
        
        print(f"   [INDEX] Consolidando {len(sorted_terms)} termos técnicos...")
        
        with open(vocab_path, "wb") as f_voc, open(postings_path, "wb") as f_pst:
            for term in sorted_terms:
                ids = sorted(self.index[term])
                offset = f_pst.tell()
                
                # --- CODIFICAÇÃO DELTA + VARINT ---
                last_id = 0
                compressed_ids = bytearray()
                for cid in ids:
                    delta = cid - last_id
                    
                    # TENTA USAR ASSEMBLY (ACELERAÇÃO)
                    try:
                        chunk = accel.encode_varint(delta)
                        if not chunk: raise Exception("ASM_FAIL")
                        compressed_ids.extend(chunk)
                    except:
                        # FALLBACK: Varint em Python Puro (Garante que o índice não saia zerado)
                        n = delta
                        while n >= 0x80:
                            compressed_ids.append((n & 0x7F) | 0x80)
                            n >>= 7
                        compressed_ids.append(n)
                    
                    last_id = cid
                
                # Grava a lista de IDs no postings.bin
                f_pst.write(compressed_ids)
                
                # Grava a entrada no vocab.bin: Termo(32b) + Offset(4b) + Len(4b)
                term_bytes = term.encode('utf-8')[:31].ljust(32, b'\x00')
                f_voc.write(struct.pack("<32sII", term_bytes, offset, len(compressed_ids)))
        
        print(f"   [INDEX] Postings: {postings_path.stat().st_size / 1024:.1f} KB | Vocab: {vocab_path.stat().st_size / 1024:.1f} KB")