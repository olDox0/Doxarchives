# diagnose_blob.py
# -*- coding: utf-8 -*-
"""Diagnóstico: Inspeciona os primeiros bytes de um blob do banco."""
import sqlite3
import sys

DB_PATH = "data/thoth_zstd_v8.db"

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
    print(f"📦 Tamanho do blob: {len(blob)} bytes")
    print(f"🔍 Primeiros 16 bytes (hex): {blob[:16].hex()}")
    print(f"🔍 Primeiros 16 bytes (raw): {blob[:16]}")
    
    # Verifica Magic Number do Zstd
    ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
    if blob[:4] == ZSTD_MAGIC:
        print("✅ Blob começa com Magic Number do Zstd (frame puro).")
        print("   → O HadesIndexerV8 gravou SEM flag do pattern_codec.")
    elif blob[0:1] == b"\x00":
        print("⚠️  Blob começa com FLAG_LEGACY (0x00).")
    elif blob[0:1] == b"\x01":
        print("⚠️  Blob começa com FLAG_PATTERN (0x01).")
    else:
        print(f"❓ Blob começa com byte desconhecido: 0x{blob[0]:02x}")
    
    # Verifica se o frame tem dictID
    # O dictID está no frame header, após o magic number
    # Frame_Header_Descriptor: bit 0-1 = Frame_Content_Size_flag, bit 2 = Single_Segment_flag, bit 5 = Dictionary_ID_flag
    if blob[:4] == ZSTD_MAGIC and len(blob) > 5:
        descriptor = blob[4]
        dict_id_flag = (descriptor >> 5) & 0x03
        print(f"🔑 Dictionary_ID_flag: {dict_id_flag}")
        if dict_id_flag == 0:
            print("   → Frame NÃO tem dictID (comprimido SEM dicionário).")
        else:
            print(f"   → Frame TEM dictID (comprimido COM dicionário).")
    
    conn.close()

if __name__ == "__main__":
    main()