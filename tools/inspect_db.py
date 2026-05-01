# tools/inspect_db.py
import sqlite3
import zstandard as zstd
import os

def inspect_nexus_db(db_path="data/knowledge.db"):
    if not os.path.exists(db_path):
        print("❌ Banco não encontrado.")
        return

    conn = sqlite3.connect(db_path)
    dctx = zstd.ZstdDecompressor()
    
    print(f"🧐 [INSPECT] Analisando: {db_path}")
    cursor = conn.execute("SELECT id, title, length(prose) FROM articles LIMIT 10")
    
    print(f"{'ID':<5} | {'Title':<30} | {'Size (Comp)'}")
    print("-" * 50)
    for row in cursor:
        print(f"{row[0]:<5} | {row[1][:30]:<30} | {row[2]} bytes")
        
    # Pega o conteúdo do primeiro artigo para ver se é lixo binário
    cursor = conn.execute("SELECT prose FROM articles LIMIT 1")
    first = cursor.fetchone()
    if first:
        raw_text = dctx.decompress(first[0]).decode('utf-8', errors='ignore')
        print("\n📝 [Amostra de Conteúdo]:")
        print(raw_text[:500]) # Primeiros 500 chars

    conn.close()

if __name__ == "__main__":
    inspect_nexus_db()