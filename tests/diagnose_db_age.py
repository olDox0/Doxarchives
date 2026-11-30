# diagnose_db_age.py
# -*- coding: utf-8 -*-
"""Diagnóstico: Verifica se o banco tem dados antigos (INSERT OR IGNORE)."""
import sqlite3
import os
from datetime import datetime

DB_PATH = "data/thoth_zstd_v8.db"

def main():
    if not os.path.exists(DB_PATH):
        print(f"❌ Banco não encontrado: {DB_PATH}")
        return
    
    # Data de modificação do arquivo
    mtime = os.path.getmtime(DB_PATH)
    print(f"📦 Banco: {DB_PATH}")
    print(f"🕐 Última modificação: {datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"📏 Tamanho: {os.path.getsize(DB_PATH) / 1024 / 1024:.1f} MB")
    print()
    
    conn = sqlite3.connect(DB_PATH)
    
    # Conta artigos
    count = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    print(f"📊 Artigos no banco: {count}")
    
    # Verifica se há artigos com path duplicado
    dup = conn.execute("""
        SELECT path, COUNT(*) as cnt
        FROM articles
        GROUP BY path
        HAVING cnt > 1
        LIMIT 5
    """).fetchall()
    
    if dup:
        print(f"⚠️  Paths duplicados encontrados: {len(dup)}")
    else:
        print("✅ Nenhum path duplicado.")
    
    # Verifica o primeiro e o último artigo
    first = conn.execute("SELECT MIN(id) FROM articles").fetchone()[0]
    last = conn.execute("SELECT MAX(id) FROM articles").fetchone()[0]
    print(f"🔢 IDs: {first} a {last}")
    
    conn.close()

if __name__ == "__main__":
    main()