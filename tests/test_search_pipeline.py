# tests/test_search_pipeline.py
# -*- coding: utf-8 -*-
"""
Teste Soberano do Pipeline de Busca (v8.0)
Valida: Indexação Zstd, Busca FTS5, Snippets Dinâmicos e Round-Trip.
"""
import sys
import re
import sqlite3
import zstandard as zstd
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

from src.houses.thoth_engine.searcher import NexusSearcher
from utils.doxcolors import Fore, Style

def run_search_pipeline():
    db_path = project_root / "data" / "thoth_zstd_v8.db"
    
    if not db_path.exists():
        print(f"{Fore.RED}❌ Banco de dados não encontrado: {db_path}{Style.RESET_ALL}")
        print(f"   Execute: thotharch rebuild-zstd")
        return False

    print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
    print(f"{Fore.WHITE}🔬 TESTE SOBERANO: PIPELINE DE BUSCA (v8.0){Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}\n")

    # 1. Teste de Busca e Snippet Dinâmico
    print(f"{Fore.YELLOW}1️⃣  TESTE DE BUSCA E SNIPPET DINÂMICO:{Style.RESET_ALL}")
    searcher = NexusSearcher(str(db_path))
    query = "oxidation"
    results = searcher.search(query, limit=3)
    
    if not results:
        print(f"   {Fore.RED}❌ Falha: Nenhum resultado para '{query}'{Style.RESET_ALL}")
        return False
    
    print(f"   {Fore.GREEN}✅ {len(results)} resultados encontrados para '{query}'{Style.RESET_ALL}")
    
    # Validação de Snippet (sem HTML)
    html_pattern = re.compile(r'<[^>]+>')
    clean_snippets = True
    for r in results:
        snippet = r.get('snippet', '')
        if html_pattern.search(snippet):
            print(f"   {Fore.RED}❌ Falha: Snippet contém HTML: {r['title']}{Style.RESET_ALL}")
            clean_snippets = False
        else:
            print(f"   {Fore.GREEN}✅ Snippet limpo: {r['title']} ({len(snippet)} chars){Style.RESET_ALL}")
            
    searcher.close()
    if not clean_snippets:
        return False

    # 2. Teste de Round-Trip (Descompressão)
    print(f"\n{Fore.YELLOW}2️⃣  TESTE DE ROUND-TRIP (Descompressão Zstd):{Style.RESET_ALL}")
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    
    row = conn.execute("SELECT id, title, compressed_content, raw_size FROM articles ORDER BY RANDOM() LIMIT 1").fetchone()
    
    if not row:
        print(f"   {Fore.RED}❌ Falha: Nenhum artigo no banco para teste.{Style.RESET_ALL}")
        return False

    # Tenta encontrar o dicionário usado na indexação
    dict_path = db_path.parent / "thoth_dictionary.zdict"
    if not dict_path.exists():
        dict_path = db_path.parent / "dicts" / "wikipedia_pt_computer_maxi_2026-01.zdict"

    try:
        if dict_path.exists():
            with open(dict_path, 'rb') as f:
                dctx = zstd.ZstdDecompressor(dict_data=zstd.ZstdCompressionDict(f.read()))
        else:
            dctx = zstd.ZstdDecompressor()
            
        decompressed_bytes = dctx.decompress(row['compressed_content'])
        
        # 🔥 BLITZ PATCH: raw_size é em BYTES, não em caracteres Python!
        if len(decompressed_bytes) == row['raw_size']:
            print(f"   {Fore.GREEN}✅ Round-trip perfeito!{Style.RESET_ALL}")
            print(f"      • Artigo: {row['title']}")
            print(f"      • Tamanho original (bytes): {row['raw_size']}")
            print(f"      • Tamanho descomprimido (bytes): {len(decompressed_bytes)}")
            
            # Validação extra: decodificação UTF-8 sem erros
            decoded_text = decompressed_bytes.decode('utf-8')
            print(f"      • Tamanho em caracteres: {len(decoded_text)} (UTF-8 válido)")
        else:
            print(f"   {Fore.RED}❌ Mismatch de tamanho no round-trip!{Style.RESET_ALL}")
            print(f"      • Esperado (bytes): {row['raw_size']}")
            print(f"      • Obtido (bytes): {len(decompressed_bytes)}")
            return False
            
    except Exception as e:
        print(f"   {Fore.RED}❌ Falha na descompressão: {e}{Style.RESET_ALL}")
        return False
    finally:
        conn.close()

    print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
    print(f"{Fore.GREEN}🏆 TODOS OS TESTES PASSARAM. O SISTEMA ESTÁ PRONTO PARA A FASE 2 (BENZAITEN).{Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}\n")
    return True

def test_search_pipeline():
    """Integração opcional: requer o banco Zstd local."""
    import pytest

    db_path = project_root / "data" / "thoth_zstd_v8.db"
    if not db_path.is_file() or db_path.stat().st_size == 0:
        pytest.skip("Banco de integração ausente ou vazio: data/thoth_zstd_v8.db")
    assert run_search_pipeline(), "Falha no pipeline de busca"


if __name__ == "__main__":
    success = run_search_pipeline()
    sys.exit(0 if success else 1)