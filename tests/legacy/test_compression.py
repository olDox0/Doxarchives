# test_compression.py
# -*- coding: utf-8 -*-
"""
Teste de Compressão v4.0 — Streaming Real (SAP/Strap).
NÃO carrega todos os artigos na RAM. Processa em fluxo contínuo.
"""
import os
import time
import gc
import psutil
from pathlib import Path
from src.houses.thoth_engine.extractor import ZIMExtractor
from src.houses.thoth_engine.indexer import HadesIndexer
from src.houses.thoth_engine.searcher import NexusSearcher
from utils.doxcolors import Fore, Style

def test_compression_streaming():
    print(f"{Fore.CYAN}🔬 [COMPRESSION TEST v4.0] Streaming Real (SAP/Strap)...{Style.RESET_ALL}")
    
    zim_file = "data/zim/wikipedia_en_chemistry_nopic_2026-04.zim"
    db_old = "data/thoth_old.db"
    db_new = "data/thoth_compressed.db"
    
    for f in [db_old, db_new]:
        if os.path.exists(f):
            os.remove(f)
    
    proc = psutil.Process(os.getpid())
    
    # === FASE 1: Indexação SEM compressão (Streaming) ===
    print(f"\n{Fore.YELLOW}📦 FASE 1: Indexação SEM compressão (Streaming)...{Style.RESET_ALL}")
    extractor_old = ZIMExtractor(zim_file)
    indexer_old = HadesIndexer(db_old, batch_size=500, ram_limit_mb=200)
    
    count_old = 0
    t0 = time.perf_counter()
    for article in extractor_old.yield_articles():
        if len(article['clean_text'].strip()) > 50:
            indexer_old.add_article(
                article['path'],
                article['title'],
                article['clean_text'],
                len(article['html'])
            )
            count_old += 1
            if count_old % 2000 == 0:
                ram = proc.memory_info().rss / (1024 * 1024)
                print(f"   ⚡ Processados: {count_old} artigos | RAM: {ram:.0f}MB")
            # 🔥 Libera a referência do artigo imediatamente
            del article
    
    indexer_old.flush_to_hades()
    indexer_old.optimize()
    old_time = time.perf_counter() - t0
    
    stats_old = indexer_old.get_stats()
    indexer_old.print_telemetry()
    print(f"   📊 Banco: {stats_old['db_size_mb']:.2f} MB | Média: {stats_old['avg_size_per_article_kb']:.2f} KB/artigo")
    
    # 🔥 Limpeza agressiva entre fases
    del extractor_old, indexer_old
    gc.collect()
    
    # === FASE 2: Indexação COM compressão (Streaming) ===
    print(f"\n{Fore.YELLOW}🗜️  FASE 2: Indexação COM compressão Zstd (Streaming)...{Style.RESET_ALL}")
    extractor_new = ZIMExtractor(zim_file)
    indexer_new = HadesIndexer(db_new, batch_size=500, ram_limit_mb=200)
    
    count_new = 0
    t0 = time.perf_counter()
    for article in extractor_new.yield_articles():
        if len(article['clean_text'].strip()) > 50:
            indexer_new.add_article(
                article['path'],
                article['title'],
                article['clean_text'],
                len(article['html'])
            )
            count_new += 1
            if count_new % 2000 == 0:
                ram = proc.memory_info().rss / (1024 * 1024)
                print(f"   ⚡ Processados: {count_new} artigos | RAM: {ram:.0f}MB")
            del article
    
    indexer_new.flush_to_hades()
    indexer_new.optimize()
    new_time = time.perf_counter() - t0
    
    stats_new = indexer_new.get_stats()
    indexer_new.print_telemetry()
    print(f"   📊 Banco: {stats_new['db_size_mb']:.2f} MB | Média: {stats_new['avg_size_per_article_kb']:.2f} KB/artigo")
    
    # === FASE 3: Comparação ===
    reduction = ((stats_old['db_size_mb'] - stats_new['db_size_mb']) / stats_old['db_size_mb']) * 100 if stats_old['db_size_mb'] > 0 else 0
    
    print(f"\n{Fore.GREEN}🏆 RESULTADO FINAL:{Style.RESET_ALL}")
    print(f"   ├─ Banco SEM compressão : {stats_old['db_size_mb']:.2f} MB ({old_time:.2f}s)")
    print(f"   ├─ Banco COM compressão : {stats_new['db_size_mb']:.2f} MB ({new_time:.2f}s)")
    print(f"   ├─ Redução              : {reduction:.1f}%")
    print(f"   └─ Economia             : {stats_old['db_size_mb'] - stats_new['db_size_mb']:.2f} MB")
    
    # === FASE 4: Teste de Busca ===
    print(f"\n{Fore.YELLOW}🔍 FASE 4: Teste de Busca...{Style.RESET_ALL}")
    searcher = NexusSearcher(db_new)
    
    t0 = time.perf_counter()
    results = searcher.search("oxidation", limit=5)
    search_time = time.perf_counter() - t0
    
    if results:
        print(f"   ✔ {len(results)} resultados em {search_time*1000:.1f}ms")
        for i, r in enumerate(results, 1):
            print(f"   {i}. {r['title'][:60]}")
    else:
        print(f"   ✘ Nenhum resultado encontrado")
        count = searcher.conn.execute("SELECT COUNT(*) FROM articles_fts").fetchone()[0]
        print(f"   🔍 Debug: FTS5 tem {count} entradas")
    
    searcher.close()
    
    # Limpeza
    print(f"\n{Fore.CYAN}🧹 Limpando...{Style.RESET_ALL}")
    os.remove(db_old)
    os.remove(db_new)
    print(f"   ✔ Concluído!")

if __name__ == "__main__":
    test_compression_streaming()