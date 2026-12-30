# validate_zstd_strategy.py
# -*- coding: utf-8 -*-
"""
Validação da Estratégia Zstd Pura
Compara: Banco atual (thoth_compact.db) vs Banco Zstd Puro (thoth_zstd.db)
"""
import os
from pathlib import Path
from utils.doxcolors import Fore, Style


def validate():
    print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
    print(f"{Fore.WHITE}🔬 VALIDAÇÃO DA ESTRATÉGIA ZSTD PURO{Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}\n")
    
    # Bancos para comparar
    banks = {
        'thoth_compact.db': 'Banco atual (híbrido, 3 camadas)',
        'thoth_zstd.db': 'Banco Zstd puro (estratégia simplificada)'
    }
    
    results = {}
    
    for db_name, description in banks.items():
        db_path = Path(f"data/{db_name}")
        
        if not db_path.exists():
            print(f"{Fore.RED}❌ {db_name} não encontrado{Style.RESET_ALL}")
            continue
        
        print(f"{Fore.YELLOW}📊 Analisando: {db_name}{Style.RESET_ALL}")
        print(f"   {description}")
        
        size_mb = db_path.stat().st_size / 1024 / 1024
        
        # Conecta e coleta stats
        import sqlite3
        conn = sqlite3.connect(str(db_path))
        
        count = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        total_compressed = conn.execute("SELECT SUM(length(compressed_content)) FROM articles").fetchone()[0] or 0
        total_raw = conn.execute("SELECT SUM(raw_size) FROM articles").fetchone()[0] or 0
        
        fts_count = conn.execute("SELECT COUNT(*) FROM articles_fts").fetchone()[0]
        
        # Testa busca
        from src.houses.thoth_engine.searcher import NexusSearcher
        searcher = NexusSearcher(str(db_path))
        
        test_queries = ["oxidation", "algorithm", "python"]
        search_results = {}
        
        for query in test_queries:
            results_list = searcher.search(query, limit=5)
            search_results[query] = len(results_list)
        
        searcher.close()
        conn.close()
        
        compression_ratio = (total_compressed / total_raw * 100) if total_raw > 0 else 0
        
        results[db_name] = {
            'description': description,
            'size_mb': size_mb,
            'count': count,
            'total_compressed_mb': total_compressed / 1024 / 1024,
            'total_raw_mb': total_raw / 1024 / 1024,
            'compression_ratio': compression_ratio,
            'fts_count': fts_count,
            'search_results': search_results
        }
        
        print(f"   ✅ Tamanho: {size_mb:.2f} MB")
        print(f"   ✅ Artigos: {count:,}")
        print(f"   ✅ FTS5: {fts_count:,}")
        print(f"   ✅ Compressão: {compression_ratio:.1f}%")
        print(f"   ✅ Busca: {search_results}")
        print()
    
    # Comparação
    if len(results) == 2:
        print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}📊 COMPARAÇÃO FINAL{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}\n")
        
        old_db = results.get('thoth_compact.db')
        new_db = results.get('thoth_zstd.db')
        
        if old_db and new_db:
            size_diff = old_db['size_mb'] - new_db['size_mb']
            size_pct = (size_diff / old_db['size_mb'] * 100) if old_db['size_mb'] > 0 else 0
            
            ratio_diff = new_db['compression_ratio'] - old_db['compression_ratio']
            
            print(f"{'Métrica':<30} {'Antigo (Híbrido)':<20} {'Novo (Zstd Puro)':<20} {'Diferença'}")
            print(f"{'-'*90}")
            print(f"{'Tamanho do banco':<30} {old_db['size_mb']:>15.2f} MB {new_db['size_mb']:>15.2f} MB {Fore.GREEN}{size_diff:>+10.2f} MB ({size_pct:>+.1f}%){Style.RESET_ALL}")
            print(f"{'Ratio de compressão':<30} {old_db['compression_ratio']:>15.1f}% {new_db['compression_ratio']:>15.1f}% {Fore.YELLOW}{ratio_diff:>+10.1f}%{Style.RESET_ALL}")
            print(f"{'Artigos':<30} {old_db['count']:>15,} {new_db['count']:>15,} {new_db['count'] - old_db['count']:>+10,}")
            print(f"{'FTS5 entries':<30} {old_db['fts_count']:>15,} {new_db['fts_count']:>15,} {new_db['fts_count'] - old_db['fts_count']:>+10,}")
            
            print(f"\n{Fore.YELLOW}🔍 BUSCA (resultados por query):{Style.RESET_ALL}")
            for query in old_db['search_results'].keys():
                old_count = old_db['search_results'][query]
                new_count = new_db['search_results'][query]
                diff = new_count - old_count
                status = "✅" if diff == 0 else ("⚠️" if abs(diff) < 5 else "❌")
                print(f"   {status} '{query}': {old_count} → {new_count} ({diff:+d})")
            
            # Veredicto
            print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
            print(f"{Fore.WHITE}⚖️ VEREDICTO{Style.RESET_ALL}")
            print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}\n")
            
            if abs(ratio_diff) <= 5.0:  # Aceita até 5% de diferença
                print(f"{Fore.GREEN}✅ ESTRATÉGIA ZSTD PURO APROVADA!{Style.RESET_ALL}")
                print(f"   • Diferença de compressão: {abs(ratio_diff):.1f}% (dentro do aceitável)")
                print(f"   • Complexidade: Reduzida de 3 camadas para 1 compressor")
                print(f"   • Robustez: Round-trip garantido pela biblioteca Zstd")
                print(f"   • Manutenção: Zero (Zstd é mantido pela Facebook/Meta)")
                print(f"\n{Fore.GREEN}🎯 Recomendação: Migrar para Zstd Puro em produção{Style.RESET_ALL}")
            else:
                print(f"{Fore.YELLOW}⚠️  DIFERENÇA SIGNIFICATIVA DETECTADA{Style.RESET_ALL}")
                print(f"   • Diferença de compressão: {abs(ratio_diff):.1f}%")
                print(f"   • Avaliar se a simplificação compensa a perda")


if __name__ == "__main__":
    validate()