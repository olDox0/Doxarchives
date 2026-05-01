# -*- coding: utf-8 -*-
# doxarchives_cli.py
"""
Doxarchives CLI — Nexus Knowledge Engine Entry Point.
Compliance: PASC 6.7 (Lazy Loading), PASC 6.8 (N-Colors), PASC 8.1.
"""
import sys
import os
import time
from pathlib import Path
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
        
        click.echo(f"{Fore.CYAN}📦 Gerando Índice Binário Final...")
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
    click.echo(f"{Fore.CYAN}📊 Uso de RAM Atual: {mon.get_ram_usage():.2f} MB")

@cli.command()
@click.argument('query')
@click.option('--data', '-d', default='data/', help='Diretório dos índices.')
def search(query, data):
    """[SEARCH] Busca um termo no índice binário e exibe resultados."""
    
    # PASC 6.7: Lazy Loading para inicialização instantânea
    from engine.indexer.search_engine import NexusSearcher
    
    data_path = Path(data)
    db_path = data_path / "knowledge.db"
    index_dir = data_path / "index"
    
    if not db_path.exists():
        click.secho(f"❌ Erro: Base de dados não encontrada em {db_path}", fg='red')
        return

    searcher = NexusSearcher(str(index_dir), str(db_path))
    
    click.secho(f"🔍 Buscando por: '{query}'...", fg='cyan')
    
    start_time = time.time()
    results = searcher.search(query)
    duration = time.time() - start_time
    
    if not results:
        click.echo(f"{Fore.STABLE} nenhum resultado encontrado para '{query}'.")
        return

    # PASC 8.19: Exibição Elegante dos Resultados
    click.echo(f"{Fore.SUCCESS} {len(results)} resultados encontrados em {duration:.4f}s\n")
    
    for i, res in enumerate(results, 1):
        # Header do Resultado
        header = f"{Fore.PRIMARY}{Style.BRIGHT}{i}. {res['title']}{Style.RESET_ALL}"
        click.echo(header)
        
        # Meta-info
        meta = f"{Fore.STABLE}ID: {res['id']} | Ref: {res['title'][:20]}..."
        click.echo(meta)
        
        # Snippet (PASC 8.10: Legibilidade)
        snippet = res['snippet'].replace('\n', ' ')
        click.echo(f"{Fore.WHITE}   {snippet}")
        click.echo("-" * 40)

    click.echo(f"\n{Fore.STABLE}Fim dos resultados.")

if __name__ == '__main__':
    # PASC 6.3: Windows UTF-8 Fix
    if os.name == 'nt':
        os.system('chcp 65001 > nul')
    cli()