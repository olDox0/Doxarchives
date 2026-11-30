# experiments/schema_probe.py
"""
Levantamento de schema do banco Thotharchive.
Somente leitura.
"""
import sqlite3
import sys
from pathlib import Path

def main():
    db = sys.argv[1] if len(sys.argv) > 1 else "data/thoth_zstd_v8.db"
    conn = sqlite3.connect(db)
    
    # Listar tabelas
    tables = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    
    print(f"Banco: {db}")
    print(f"Tabelas: {[t[0] for t in tables]}")
    print()
    
    for (table_name,) in tables:
        cols = conn.execute(f"PRAGMA table_info('{table_name}')").fetchall()
        count = conn.execute(f"SELECT COUNT(*) FROM [{table_name}]").fetchone()[0]
        print(f"=== {table_name} ({count} linhas) ===")
        for cid, name, dtype, notnull, default, pk in cols:
            # Medir tamanho medio da coluna se for texto/blob
            if dtype in ("TEXT", "BLOB", ""):
                try:
                    avg = conn.execute(
                        f"SELECT AVG(length([{name}])) FROM [{table_name}] "
                        f"WHERE [{name}] IS NOT NULL"
                    ).fetchone()[0]
                    avg = avg or 0
                    print(f"  {name:<30} {dtype or '?':<10} avg={avg/1024:.1f} KB")
                except:
                    print(f"  {name:<30} {dtype or '?':<10}")
            else:
                print(f"  {name:<30} {dtype or '?':<10}")
        print()
    
    # Amostra de uma linha para ver o que realmente tem
    print("=== AMOSTRA (1 linha) ===")
    try:
        row = conn.execute("SELECT * FROM articles LIMIT 1").fetchone()
        col_names = [d[0] for d in conn.execute("PRAGMA table_info('articles')").fetchall()]
        for name, val in zip(col_names, row):
            if val is None:
                print(f"  {name}: NULL")
            elif isinstance(val, bytes):
                print(f"  {name}: <BLOB {len(val)} bytes>")
                # Tentar descomprimir e ver os primeiros 200 chars
                try:
                    import zstandard as zstd
                    dict_path = Path(db).parent / "thoth_dictionary.zdict"
                    if dict_path.exists():
                        with open(dict_path, "rb") as f:
                            d = zstd.ZstdCompressionDict(f.read())
                        dctx = zstd.ZstdDecompressor(dict_data=d)
                    else:
                        dctx = zstd.ZstdDecompressor()
                    text = dctx.decompress(val).decode("utf-8", errors="ignore")[:300]
                    print(f"    preview: {text[:200]}...")
                    has_tags = "<" in text and ">" in text
                    print(f"    tem HTML tags: {has_tags}")
                except Exception as e:
                    print(f"    preview falhou: {e}")
            elif isinstance(val, str) and len(val) > 200:
                print(f"  {name}: <TEXT {len(val)} bytes>")
                print(f"    preview: {val[:200]}...")
                has_tags = "<" in val and ">" in val
                print(f"    tem HTML tags: {has_tags}")
            else:
                print(f"  {name}: {val}")
    except Exception as e:
        print(f"  Erro: {e}")
    
    conn.close()

if __name__ == "__main__":
    main()