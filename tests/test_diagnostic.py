# test_diagnostic.py
# -*- coding: utf-8 -*-
"""
Script de Teste Rápido para Diagnóstico do Pipeline Thoth.
"""
import os
import sys
import sqlite3
import zstandard as zstd
from pathlib import Path

# Adiciona o caminho do projeto ao sys.path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from src.houses.thoth_engine.diagnostics import ThothDiagnostics
from utils.doxcolors import Fore, Style

def create_test_db():
    """Cria um banco de teste com dados de exemplo."""
    db_path = "data/test_diagnostic.db"
    
    # Remove o banco anterior
    if os.path.exists(db_path):
        os.remove(db_path)
    
    conn = sqlite3.connect(db_path)
    cctx = zstd.ZstdCompressor(level=3)
    
    # Cria as tabelas
    conn.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            path TEXT UNIQUE,
            title TEXT,
            compressed_content BLOB,
            raw_size INTEGER
        )
    """)
    
    conn.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5(
            title,
            content,
            tokenize='porter unicode61 remove_diacritics 2'
        )
    """)
    
    # Insere dados de teste
    test_data = [
        ("Oxidation Process", "Oxidation is a chemical reaction that involves the loss of electrons. Common examples include the rusting of iron and the browning of apples."),
        ("Acid-Base Chemistry", "Acids are substances that donate protons (H+ ions) in solution. Bases are substances that accept protons. The pH scale measures acidity from 0 to 14."),
        ("Python Programming", "Python is a high-level programming language known for its readability and versatility. It supports multiple programming paradigms including procedural, object-oriented, and functional programming."),
        ("Database Systems", "A database is an organized collection of structured information stored electronically. SQL is the standard language for managing and manipulating databases."),
    ]
    
    for title, content in test_data:
        compressed = cctx.compress(content.encode('utf-8'))
        conn.execute(
            "INSERT INTO articles (path, title, compressed_content, raw_size) VALUES (?, ?, ?, ?)",
            (f"/test/{title.lower().replace(' ', '_')}", title, compressed, len(content))
        )
        conn.execute(
            "INSERT INTO articles_fts (title, content) VALUES (?, ?)",
            (title, content)
        )
    
    conn.commit()
    conn.close()
    
    print(f"{Fore.SUCCESS}✅ Banco de teste criado: {db_path}{Style.RESET_ALL}")
    return db_path


def main():
    print(f"{Fore.PRIMARY}🔬 [TEST DIAGNOSTIC] Iniciando Teste de Diagnóstico...{Style.RESET_ALL}")
    
    # Cria o banco de teste
    db_path = create_test_db()
    
    # Executa o diagnóstico
    diag = ThothDiagnostics(db_path)
    
    try:
        diag.run_full_diagnostic()
    finally:
        diag.close()
    
    # Limpa o banco de teste
    os.remove(db_path)
    print(f"\n{Fore.SUCCESS}✅ Teste Concluído!{Style.RESET_ALL}")


if __name__ == "__main__":
    main()