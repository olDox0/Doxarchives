# -*- coding: utf-8 -*-
import os
import sys
import shutil
from pathlib import Path

# Garante que o projeto pode importar seus próprios módulos
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from tools.diagnostics import run_environment_check
from engine.processor.text_utils import clean_html_prose, extract_code_blobs, create_search_tokens
from engine.indexer.inverted import InvertedIndexBuilder
from engine.indexer.search_engine import NexusSearcher
from utils.doxcolors import Fore, Style

def dry_run():
    print(f"{Fore.PRIMARY}🧪 [DRY RUN] Iniciando Teste de Integração Nexus...{Style.RESET_ALL}")
    
    # 1. Diagnóstico Inicial (PASC 8.1)
    if not run_environment_check():
        print(f"{Fore.ERROR}❌ Falha no diagnóstico de ambiente. Abortando teste.")
        return

    # 2. Dados de Teste (PASC 8.7 - Contrato de Dados)
    sample_html = """
    <html>
        <head><title>Test: Chemistry of Oxidation</title></head>
        <body>
            <h1>Oxidation Process</h1>
            <p>Oxidation is a chemical reaction that involves the loss of electrons.</p>
            <pre><code>def calculate_oxidation(val): return val * 2</code></pre>
            <p>Common examples include the rusting of iron.</p>
        </body>
    </html>
    """
    
    # 3. Preparação de Diretório Temporário (PASC 8.20)
    test_dir = Path("data_test")
    if test_dir.exists(): shutil.rmtree(test_dir)
    test_dir.mkdir()
    (test_dir / "index").mkdir()
    
    db_path = test_dir / "knowledge.db"
    
    print(f"\n{Fore.CYAN}Step 1: Processamento de Texto...{Style.RESET_ALL}")
    prose = clean_html_prose(sample_html)
    snippets = extract_code_blobs(sample_html)
    tokens = create_search_tokens(prose)
    
    print(f"  └─ Prosa: {prose[:50]}...")
    print(f"  └─ Snippets: {len(snippets)} encontrados (Lang: {snippets[0]['lang'] if snippets else 'N/A'})")
    print(f"  └─ Tokens: {tokens[:5]}")

    print(f"\n{Fore.CYAN}Step 2: Construção do Índice e DB...{Style.RESET_ALL}")
    import sqlite3
    import zstandard as zstd
    
    # Simula o Storage do Pipeline
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, title TEXT, prose BLOB)")
    cctx = zstd.ZstdCompressor(level=9)
    compressed_prose = cctx.compress(prose.encode('utf-8'))
    conn.execute("INSERT INTO articles (id, title, prose) VALUES (?, ?, ?)", (1, "Oxidation", compressed_prose))
    conn.commit()
    conn.close()
    
    # Constrói índice binário
    builder = InvertedIndexBuilder()
    builder.add_document(1, tokens)
    builder.write(str(test_dir / "index"))

    print(f"\n{Fore.CYAN}Step 3: Teste de Busca (O(log N))...{Style.RESET_ALL}")
    searcher = NexusSearcher(str(test_dir / "index"), str(db_path))
    
    query = "oxidation"
    results = searcher.search(query)
    
    if results and results[0]['title'] == "Oxidation":
        print(f"{Fore.SUCCESS}✅ SUCESSO: Resultado encontrado e decodificado!{Style.RESET_ALL}")
        print(f"  └─ Snippet: {results[0]['snippet']}")
    else:
        print(f"{Fore.ERROR}❌ FALHA: O termo '{query}' não retornou resultados.")

if __name__ == "__main__":
    try:
        dry_run()
    except Exception:
        from utils.rescue import activate_protocol
        import traceback
        activate_protocol(traceback.format_exc())