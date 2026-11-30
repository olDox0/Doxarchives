#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Thotharchive Diagnostic Script
Investiga: fechamento prematuro da GUI + dicionário ausente
"""
import os
import sys
import sqlite3
from pathlib import Path

print("=" * 80)
print("THOTHARCHIVE DIAGNOSTIC v1.0")
print("=" * 80)

# 1. Verificar estrutura de arquivos
print("\n[1/6] Verificando estrutura de arquivos...")
project_root = Path(__file__).parent if '__file__' in dir() else Path.cwd()
data_dir = project_root / "data"

required_files = {
    "banco": data_dir / "thoth_zstd_v8.db",
    "dicionário": data_dir / "thoth_dictionary.zdict",
}

for name, path in required_files.items():
    if path.exists():
        size_mb = path.stat().st_size / (1024 * 1024)
        print(f"  ✅ {name}: {path.name} ({size_mb:.1f} MB)")
    else:
        print(f"  ❌ {name}: NÃO ENCONTRADO em {path}")

# 2. Verificar schema do banco
print("\n[2/6] Verificando schema do banco...")
db_path = data_dir / "thoth_zstd_v8.db"
if db_path.exists():
    try:
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        
        # Lista todas as tabelas
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = cursor.fetchall()
        print(f"  Tabelas encontradas: {len(tables)}")
        for table in tables:
            print(f"    - {table[0]}")
        
        # Verifica colunas da tabela articles
        if ('articles',) in tables:
            cursor.execute("PRAGMA table_info(articles)")
            columns = cursor.fetchall()
            print(f"\n  Colunas em 'articles':")
            for col in columns:
                print(f"    - {col[1]} ({col[2]})")
        
        # Conta artigos
        cursor.execute("SELECT COUNT(*) FROM articles")
        count = cursor.fetchone()[0]
        print(f"\n  Total de artigos: {count:,}")
        
        # Verifica se tem dados reais
        cursor.execute("SELECT title FROM articles LIMIT 5")
        samples = cursor.fetchall()
        print(f"\n  Amostra de títulos:")
        for sample in samples:
            print(f"    - {sample[0]}")
        
        conn.close()
    except Exception as e:
        print(f"  ❌ Erro ao ler banco: {e}")
else:
    print("  ❌ Banco não encontrado")

# 3. Verificar dicionário Zstd
print("\n[3/6] Verificando dicionário Zstd...")
dict_path = data_dir / "thoth_dictionary.zdict"
if dict_path.exists():
    try:
        size_kb = dict_path.stat().st_size / 1024
        print(f"  ✅ Dicionário encontrado: {size_kb:.1f} KB")
        
        # Tenta ler os primeiros bytes
        with open(dict_path, 'rb') as f:
            header = f.read(16)
            print(f"  Header (hex): {header.hex()}")
    except Exception as e:
        print(f"  ❌ Erro ao ler dicionário: {e}")
else:
    print("  ❌ Dicionário NÃO ENCONTRADO")
    print("  💡 Isso explica o warning: 'Dicionário não encontrado, usando Zstd puro'")

# 4. Verificar arquivos do frontend
print("\n[4/6] Verificando frontend...")
frontend_dir = project_root / "src" / "houses" / "benzaiten_gui" / "frontend"
if frontend_dir.exists():
    print(f"  ✅ Pasta frontend encontrada")
    partials_dir = frontend_dir / "partials"
    if partials_dir.exists():
        partials = list(partials_dir.glob("*.html"))
        print(f"  Partials HTML: {len(partials)} arquivos")
        for p in partials:
            print(f"    - {p.name}")
else:
    print(f"  ❌ Pasta frontend NÃO ENCONTRADA em {frontend_dir}")

# 5. Verificar logs Soteria
print("\n[5/6] Analisando logs Soteria recentes...")
print("  ⚠️  Baseado nos logs fornecidos:")
print("    - RUN_LOOP_START: OK")
print("    - EVAL_JS (r1 stats): OK (307ms)")
print("    - EVAL_JS (r2 search): OK (486ms)")
print("    - [GANESHA] mini-index: OK (10224ms) ⚠️ DEPOIS das buscas!")
print("    - RUN_LOOP_DONE: OK")
print("    - Janela fechou: ❌ PROBLEMA")

# 6. Hipóteses
print("\n[6/6] Hipóteses do problema:")
print("  1. ⚠️  Dicionário Zstd ausente pode estar causando:")
print("     - Falhas silenciosas na descompressão de artigos")
print("     - Timeout no carregamento do frontend")
print("     - Exceções não capturadas no handler de busca")
print()
print("  2. ⚠️  Ganesha construído DEPOIS das buscas sugere:")
print("     - Race condition: janela fecha antes do Ganesha terminar")
print("     - Ganesha está bloqueando o event loop")
print()
print("  3. ⚠️  Possível exceção silenciosa em:")
print("     - handlers.py (processamento de artigos)")
print("     - hermes_router.py (despacho de respostas)")
print("     - thoth_window.py (loop do WebView2)")

print("\n" + "=" * 80)
print("RECOMENDAÇÕES:")
print("=" * 80)
print("1. Treinar dicionário Zstd:")
print("   python -m src.houses.thoth_engine.dictionary_trainer data/zim/wikipedia_en_chemistry_nopic_2026-04.zim")
print()
print("2. Executar GUI com logs verbosos:")
print("   $env:THOTH_DEBUG=1; thotharch gui")
print()
print("3. Testar busca direta (sem GUI):")
print("   thotharch search 'oxidation' --db data/thoth_zstd_v8.db --limit 5")
print("=" * 80)