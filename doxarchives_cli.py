# -*- coding: utf-8 -*-
# doxarchives_cli.py
"""
Doxarchives CLI — Nexus Knowledge Engine Entry Point.
Compliance: PASC 6.7 (Lazy Loading), PASC 6.8 (N-Colors), PASC 8.1.
"""
import sys
import os
import re
import time
from pathlib import Path
from utils.doxcolors import Fore, Style
import click

# PASC 6.8: Importação leve de cores (Nexus UI)
try:
    from utils.doxcolors import Fore, Style
except ImportError:
    class MockColor:
        def __getattr__(self, name): return ""
    Fore = Style = MockColor()

@click.group()
def cli():
    """Doxarchives — Engine de Conhecimento Nexus para Ambientes Limitados."""
    pass

@cli.command()
@click.argument('zim_path', type=click.Path(exists=True))
@click.option('--output', '-o', default='data/', help='Pasta de saída.')
@click.option('--batch', default=100, help='Tamanho do lote.')
def index(zim_path, output, batch):
    """[INDEXER] Processa o ZIM de Química (22MB)."""
    from engine.indexer.pipeline import DataPipeline
    from engine.indexer.inverted import InvertedIndexBuilder
    from utils.telemetry import ExecutionLogger
    
    out_path = Path(output)
    out_path.mkdir(parents=True, exist_ok=True)
    db_file = out_path / "knowledge.db"
    index_dir = out_path / "index"

    # PASC 8.12: Estado controlado para o Builder
    builder = InvertedIndexBuilder()

    with ExecutionLogger('Indexação', zim_path, {'batch': batch}) as logger:
        click.secho(f"\n{Fore.PRIMARY}🛠️  Iniciando Indexação de Química...", bold=True)
        
        # O Pipeline precisa de um callback ou de uma forma de coletar tokens.
        # Por simplicidade e conformidade PASC 8.13, vamos modificar o pipeline 
        # levemente para retornar os tokens processados.
        
        pipeline = DataPipeline(
            zim_path=zim_path, 
            db_path=str(db_file), 
            batch_size=batch
        )
        
        # Sobrescrevemos o método de storage ou usamos uma lista compartilhada 
        # para o builder (apenas os tokens e IDs, que são leves).
        
        # Iniciamos a execução
        pipeline.run()
        
        # Após o pipeline.run(), o banco está pronto. 
        # Agora, para conformidade PASC 6.4, vamos extrair os tokens do DB 
        # para gerar o índice binário final sem re-processar o ZIM.
        
        print(f"{Fore.CYAN}📦 Gerando Índice Binário Final...")
        import sqlite3
        import zstandard as zstd
        dctx = zstd.ZstdDecompressor()
        
        conn = sqlite3.connect(str(db_file))
        cursor = conn.execute("SELECT id, title, prose FROM articles")
        
        for row in cursor:
            doc_id, title, compressed_prose = row
            
            # Decodifica a prosa para pegar os termos (PASC 6.13)
            prose = dctx.decompress(compressed_prose).decode('utf-8', errors='ignore')
            
            from engine.processor.text_utils import create_search_tokens
            # Indexa Título + Conteúdo (PASC 2 - Anti-Regressividade)
            tokens = create_search_tokens(title + " " + prose)
            
            builder.add_document(doc_id, tokens)
        conn.close()

        builder.write(str(index_dir))
        
    click.secho(f"\n✅ Concluído! {zim_path} indexado.", fg='green')

@cli.command()
def stats():
    """[DIAGNOSTIC] Exibe estatísticas de uso de hardware e saúde do índice."""
    from tools.diagnostics import run_environment_check # Lazy Load
    from tools.processing_utils import PerformanceMonitor
    
    run_environment_check()
    mon = PerformanceMonitor()
    print(f"{Fore.CYAN}📊 Uso de RAM Atual: {mon.get_ram_usage():.2f} MB")

@cli.command()
@click.argument('query')
@click.option('--data', '-d', default='data/', help='Diretório dos índices.')
def search(query, data):
    """[SEARCH] Busca um termo e exibe com UI Nexus (Laranja/Esmeralda)."""
    from engine.indexer.search_engine import NexusSearcher
    
    data_path = Path(data)
    db_path = data_path / "knowledge.db"
    index_dir = data_path / "index"
    
    if not db_path.exists():
        click.secho(f"❌ Erro: Base de dados não encontrada.", fg='red')
        return

    searcher = NexusSearcher(str(index_dir), str(db_path))
    results = searcher.search(query)
    
    if not results:
        print(f"{Fore.STABLE}Nenhum resultado para '{query}'.")
        return

    for i, res in enumerate(results, 1):
        # 1. Título em LARANJA (Upper)
        print(f"\n{Fore.ORANGE }■ {res['title'].upper()}{Style.RESET_ALL}")
        
        # 2. Meta-info em Cinza
        print(f"{Fore.STABLE}   [REF: {res['id']:05d} | NEXUS-ARCHIVE]{Style.RESET_ALL}")

        # 3. Highlighting em ESMERALDA
        snippet = res['snippet']
        # Faz o destaque da palavra buscada
        highlighted = re.sub(
            f"({re.escape(query)})", 
            f"{Fore.EMERALD}{Style.BRIGHT}\\1{Style.RESET_ALL}{Fore.WHITE}", 
            snippet, 
            flags=re.IGNORECASE
        )
        
        print(f"{Fore.WHITE}   {highlighted}{Style.RESET_ALL}")
        
        # Divisória Nexus
        # 4. Exibição de Códigos/Fórmulas (Markdown Style)
        if res['codes']:
            for code_obj in res['codes']:
                lang = code_obj['lang'].upper()
                print(f"\n   {Fore.STABLE}┌── {lang} CODE BLOCK ──┐")
                
                # Indenta o código para legibilidade
                indented_code = "   │ " + code_obj['code'].replace('\n', '\n   │ ')
                print(f"{Fore.LIGHTBLACK_EX}{indented_code}")
                print(f"   {Fore.STABLE}└──────────────────────┘")

        print(f"{Fore.GREY}   " + "─" * 55)

    print(f"\n{Fore.STABLE}Busca finalizada.{Style.RESET_ALL}")

if __name__ == '__main__':
    # PASC 6.3: Windows UTF-8 Fix
    if os.name == 'nt':
        os.system('chcp 65001 > nul')
    cli()