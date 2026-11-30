# diagnose_dict_id.py
# -*- coding: utf-8 -*-
"""Diagnóstico: Compara o dictID do frame Zstd com o dictID do arquivo .zdict."""
import sqlite3
import struct
import zstandard as zstd
from pathlib import Path

DB_PATH = "data/thoth_zstd_v8.db"
DICT_PATH = "data/thoth_dictionary.zdict"

def extract_dict_id_from_frame(blob: bytes) -> int:
    """Extrai o dictID de um frame Zstd."""
    if blob[:4] != b"\x28\xb5\x2f\xfd":
        return -1  # Não é um frame Zstd
    
    descriptor = blob[4]
    dict_id_flag = (descriptor >> 5) & 0x03
    
    if dict_id_flag == 0:
        return 0  # Sem dictID
    
    # O dictID vem logo após o descriptor
    # O tamanho depende do flag: 1=1 byte, 2=2 bytes, 3=4 bytes
    offset = 5
    
    # Se Single_Segment_flag (bit 2) está setado, não há Window_Descriptor
    single_segment = (descriptor >> 2) & 0x01
    if not single_segment:
        offset += 1  # Pula Window_Descriptor (1 byte)
    
    if dict_id_flag == 1:
        return blob[offset]
    elif dict_id_flag == 2:
        return struct.unpack_from("<H", blob, offset)[0]
    elif dict_id_flag == 3:
        return struct.unpack_from("<I", blob, offset)[0]
    return -1

def extract_dict_id_from_file(dict_path: str) -> int:
    """Extrai o dictID de um arquivo .zdict."""
    try:
        with open(dict_path, 'rb') as f:
            dict_bytes = f.read()
        d = zstd.ZstdCompressionDict(dict_bytes)
        return d.dict_id()
    except Exception as e:
        print(f"   ❌ Erro ao ler dicionário: {e}")
        return -1

def main():
    print("=" * 60)
    print("🔍 DIAGNÓSTICO DE DICTID")
    print("=" * 60)
    
    # 1. DictID do frame no banco
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT id, title, compressed_content FROM articles LIMIT 1").fetchone()
    conn.close()
    
    if not row:
        print("❌ Nenhum artigo encontrado.")
        return
    
    blob = row[2]
    frame_dict_id = extract_dict_id_from_frame(blob)
    print(f"\n📄 Artigo: {row[1]} (ID: {row[0]})")
    print(f"🔑 DictID no frame Zstd : {frame_dict_id} (0x{frame_dict_id:08X})")
    
    # 2. DictID do arquivo .zdict
    if Path(DICT_PATH).exists():
        file_dict_id = extract_dict_id_from_file(DICT_PATH)
        print(f"📦 DictID no .zdict     : {file_dict_id} (0x{file_dict_id:08X})")
    else:
        print(f"❌ Arquivo não encontrado: {DICT_PATH}")
        file_dict_id = -1
    
    # 3. Verifica outros .zdict na pasta
    print(f"\n📂 Arquivos .zdict na pasta data/:")
    data_dir = Path("data")
    zdicts = list(data_dir.glob("*.zdict"))
    if not zdicts:
        print("   (nenhum)")
    for zd in zdicts:
        did = extract_dict_id_from_file(str(zd))
        marker = " ← USADO PELO SEARCHER" if zd.name == Path(DICT_PATH).name else ""
        print(f"   • {zd.name:<35} dictID={did} (0x{did:08X}){marker}")
    
    # 4. Veredicto
    print(f"\n{'=' * 60}")
    if frame_dict_id == file_dict_id:
        print("✅ DICTIDs COINCIDEM — o problema é outro.")
    else:
        print("❌ DICTIDs DIFERENTES — causa raiz confirmada!")
        print(f"   O frame foi comprimido com dictID {frame_dict_id},")
        print(f"   mas o searcher está carregando dictID {file_dict_id}.")
        print(f"\n🛠️  SOLUÇÃO: Apagar o banco e reindexar com o dicionário atual.")
    print("=" * 60)

if __name__ == "__main__":
    main()