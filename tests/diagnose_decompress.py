# diagnose_decompress.py
# -*- coding: utf-8 -*-
"""Diagnóstico: Tenta descomprimir com e sem dicionário."""
import sqlite3
import zstandard as zstd
from pathlib import Path

DB_PATH = "data/thoth_zstd_v8.db"
DICT_PATH = "data/thoth_dictionary.zdict"

def main():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    
    row = conn.execute(
        "SELECT id, title, compressed_content FROM articles LIMIT 1"
    ).fetchone()
    
    if not row:
        print("❌ Nenhum artigo encontrado.")
        return
    
    blob = row['compressed_content']
    print(f"📄 Artigo: {row['title']} (ID: {row['id']})")
    print(f"📦 Blob: {len(blob)} bytes")
    print()
    
    # 1. Tenta SEM dicionário
    print("1️⃣  Tentando descomprimir SEM dicionário...")
    try:
        dctx_plain = zstd.ZstdDecompressor()
        result = dctx_plain.decompress(blob)
        print(f"   ✅ SUCESSO! {len(result)} bytes descomprimidos.")
        print(f"   📝 Primeiros 100 chars: {result[:100].decode('utf-8', errors='ignore')}")
    except Exception as e:
        print(f"   ❌ FALHOU: {e}")
    
    print()
    
    # 2. Tenta COM dicionário
    print("2️⃣  Tentando descomprimir COM dicionário...")
    if Path(DICT_PATH).exists():
        try:
            with open(DICT_PATH, 'rb') as f:
                dict_data = zstd.ZstdCompressionDict(f.read())
            dctx_dict = zstd.ZstdDecompressor(dict_data=dict_data)
            result = dctx_dict.decompress(blob)
            print(f"   ✅ SUCESSO! {len(result)} bytes descomprimidos.")
        except Exception as e:
            print(f"   ❌ FALHOU: {e}")
    else:
        print(f"   ⚠️  Dicionário não encontrado: {DICT_PATH}")
    
    conn.close()

if __name__ == "__main__":
    main()