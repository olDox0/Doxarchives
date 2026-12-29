# thoth_cli.py
# -*- coding: utf-8 -*-
"""
Thoth CLI v2 — Orquestrador enxuto para ambiente limitado.
Comandos essenciais: index, search, stats, gui, train-dict.
"""
import sys
import time
import asyncio
import click
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils.doxcolors import Fore, Style
from src.houses.update_manager.cli_support import read_cli_version
from src.houses.update_manager.cli import register_update_commands

CLI_VERSION = read_cli_version(PROJECT_ROOT)


@click.group()
@click.version_option(version=CLI_VERSION, prog_name="thotharch")
def cli():
    """📖 Thotharchive v2 — Motor de Conhecimento Soberano."""
    pass


@cli.command()
@click.argument('zim_path', type=click.Path(exists=True))
@click.option('--db', default='data/thoth.db', help='Caminho do banco.')
@click.option('--dict', 'dict_path', default=None, help='Dicionário Zstd (.zdict).')
@click.option('--batch', default=2000, help='Tamanho do lote (menor = menos RAM).')
def index(zim_path, db, dict_path, batch):
    """🚀 Indexa um ZIM no banco SQLite + FTS5."""
    from src.houses.thoth_engine.strap_pipeline import StrapPipeline

    if dict_path is None:
        parent = Path(db).parent
        cands = sorted(parent.glob("*.zdict")) + sorted((parent / "dicts").glob("*.zdict"))
        if cands:
            dict_path = str(cands[0])
            click.echo(f"{Fore.GREEN}🧠 Dict: {Path(dict_path).name}{Style.RESET_ALL}")
        else:
            click.echo(f"{Fore.YELLOW}⚠️  Sem dicionário. Zstd puro.{Style.RESET_ALL}")

    zim = Path(zim_path)
    zim_mb = zim.stat().st_size / (1024 * 1024)
    click.echo(f"{Fore.CYAN}🚀 Indexando {zim.name} ({zim_mb:.1f} MB){Style.RESET_ALL}")
    click.echo(f"   💾 DB: {db}")
    click.echo(f"   📦 Batch: {batch}")

    db_path = Path(db)
    if db_path.exists():
        raise click.ClickException(
            f"Destino já existe: {db_path}. Indexação cancelada para preservar os dados. "
            "Escolha outro caminho de saída; não remova o banco automaticamente."
        )

    t0 = time.perf_counter()
    pipeline = StrapPipeline(str(zim), str(db), use_kiwix=False, dict_path=dict_path)
    asyncio.run(pipeline.run())

    elapsed = time.perf_counter() - t0
    db_size = Path(db).stat().st_size / (1024 * 1024) if Path(db).exists() else 0
    ratio = (db_size / zim_mb * 100) if zim_mb > 0 else 0

    click.echo(f"\n{Fore.GREEN}✅ Indexação concluída em {elapsed:.1f}s{Style.RESET_ALL}")
    click.echo(f"   📦 ZIM: {zim_mb:.1f} MB → DB: {db_size:.1f} MB ({ratio:.1f}%)")


@cli.command('train-dict')
@click.argument('zim_path', type=click.Path(exists=True))
@click.option('--samples', default=5000, help='Amostras para treinamento.')
@click.option('--size', default=110, help='Tamanho do dict em KB.')
@click.option('--out', default=None, help='Caminho de saída.')
def train_dict(zim_path, samples, size, out):
    """🧠 Treina dicionário Zstd específico para um ZIM."""
    from src.houses.thoth_engine.dict_trainer_per_zim import DictTrainerPerZIM

    zim = Path(zim_path)
    click.echo(f"{Fore.CYAN}🧠 Treinando dict para {zim.name}...{Style.RESET_ALL}")

    trainer = DictTrainerPerZIM(str(zim), dict_size_kb=size)
    s = trainer.extract_samples(samples)

    if not s:
        click.echo(f"{Fore.RED}❌ Nenhuma amostra extraída.{Style.RESET_ALL}")
        return

    click.echo(f"   📊 Amostras: {len(s)}")
    d = trainer.train(s)

    out_dir = out or 'data/dicts'
    path = trainer.save(d, output_dir=out_dir)
    trainer.test_effectiveness(d, s)

    click.echo(f"\n{Fore.GREEN}✅ Dict salvo: {path}{Style.RESET_ALL}")


def _resolve_cli_dict_path(db_path):
    """Match NexusSearcher's legacy per-database dictionary discovery."""
    parent = Path(db_path).parent
    candidates = sorted(parent.glob("*.zdict"))
    if not candidates:
        candidates = sorted((parent / "dicts").glob("*.zdict"))
    return str(candidates[0]) if candidates else ""


@cli.command()
@click.argument('query')
@click.option(
    '--db',
    'db_paths',
    multiple=True,
    default=(),
    help='Banco Hades. Pode ser repetido para busca federada. Padrão: data/thoth.db.',
)
@click.option(
    '--dict',
    'dict_paths',
    multiple=True,
    default=(),
    help='Dicionário Zstd. Um caminho é compartilhado; vários devem corresponder à ordem dos --db.',
)
@click.option('--limit', default=10, type=click.IntRange(min=0), help='Máximo de resultados globais.')
def search(query, db_paths, dict_paths, limit):
    """Busca em um ou vários índices Hades/FTS5."""
    from src.houses.thoth_engine.federated import FederatedEngine, HadesSource

    if not db_paths:
        db_paths = ('data/thoth.db',)
    if dict_paths and len(dict_paths) not in (1, len(db_paths)):
        raise click.ClickException(
            "Informe um único --dict para todas as fontes ou um --dict por --db, na mesma ordem."
        )

    sources = []
    for index, db_path in enumerate(db_paths):
        if dict_paths:
            dictionary = dict_paths[0] if len(dict_paths) == 1 else dict_paths[index]
        else:
            dictionary = _resolve_cli_dict_path(db_path)
        source_id = f"{index}:{Path(db_path).stem or 'hades'}"
        sources.append(HadesSource(source_id, db_path, dict_path=dictionary))

    response = FederatedEngine(sources).search(query, limit=limit)

    if response.failures:
        click.echo(f"{Fore.YELLOW}Falha em {len(response.failures)} fonte(s):{Style.RESET_ALL}")
        for failure in response.failures:
            click.echo(f"  [{failure.source_id}] {failure.error}")

    if not response.results:
        if response.failures:
            click.echo(f"{Fore.RED}Nenhuma fonte retornou resultados válidos.{Style.RESET_ALL}")
        else:
            click.echo(f"{Fore.YELLOW}Nenhum resultado para '{query}'{Style.RESET_ALL}")
        return

    click.echo(
        f"\n{Fore.CYAN}🔍 {len(response.results)} resultado(s) federado(s) "
        f"para '{query}':{Style.RESET_ALL}"
    )
    for result in response.results:
        refs = ", ".join(
            f"{ref.source_id}#{ref.record_id}" for ref in result.source_refs
        )
        click.echo(
            f"  {Fore.GREEN}[{result.source_id}#{result.record_id}] "
            f"{result.title}{Style.RESET_ALL}"
        )
        click.echo(f"    {result.snippet[:120]}...")
        click.echo(f"    RRF={result.score:.6f} | fontes: {refs}")


@cli.command()
@click.option('--db', default='data/thoth.db', help='Caminho do banco.')
def stats(db):
    """📊 Estatísticas do banco."""
    import sqlite3

    if not Path(db).exists():
        click.echo(f"{Fore.RED}❌ Banco não encontrado: {db}{Style.RESET_ALL}")
        return

    conn = sqlite3.connect(db)
    count = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    total_raw = conn.execute("SELECT SUM(raw_size) FROM articles").fetchone()[0] or 0
    db_bytes = Path(db).stat().st_size
    conn.close()

    raw_mb = total_raw / (1024 * 1024)
    db_mb = db_bytes / (1024 * 1024)

    click.echo(f"\n{Fore.CYAN}📊 Estatísticas:{Style.RESET_ALL}")
    click.echo(f"   📄 Artigos: {count}")
    click.echo(f"   📦 Conteúdo bruto: {raw_mb:.1f} MB")
    click.echo(f"   💾 DB no disco: {db_mb:.1f} MB")
    click.echo(f"   🗜️  Ratio: {db_bytes / total_raw * 100:.1f}%" if total_raw else "")

@cli.command('analyze-dict')
@click.argument('zim_path', type=click.Path(exists=True))
@click.option('--samples', default=5000, help='Amostras para análise.')
def analyze_dict(zim_path, samples):
    """📏 Analisa o tamanho ótimo de dicionário para um ZIM."""
    from src.houses.thoth_engine.dict_trainer_per_zim import DictTrainerPerZIM
    from src.houses.thoth_engine.dict_size_analyzer import DictSizeAnalyzer

    zim = Path(zim_path)
    click.echo(f"{Fore.CYAN}📏 Analisando tamanho ótimo de dict para {zim.name}...{Style.RESET_ALL}")

    trainer = DictTrainerPerZIM(str(zim), dict_size_kb=110)
    s = trainer.extract_samples(samples)

    if not s:
        click.echo(f"{Fore.RED}❌ Nenhuma amostra extraída.{Style.RESET_ALL}")
        return

    analyzer = DictSizeAnalyzer(s)
    result = analyzer.analyze()

    if result['recommended_size_kb'] > 0:
        click.echo(f"\n{Fore.GREEN}💡 Recomendação: treinar dict com {result['recommended_size_kb']} KB{Style.RESET_ALL}")
    else:
        click.echo(f"\n{Fore.YELLOW}⚠️  Dicionário não se paga para este corpus.{Style.RESET_ALL}")

@cli.command('discover-patterns')
@click.argument('zim_path', type=click.Path(exists=True))
@click.option('--samples', default=500, help='Artigos para descoberta.')
@click.option('--out', default='data/thoth_patterns.ptst', help='Saída do PatternStore.')
def discover_patterns(zim_path, samples, out):
    """🔍 Descobre padrões HTML e salva o PatternStore."""
    from src.houses.thoth_engine.pattern_store import PatternStore
    from src.houses.thoth_engine.extractor import ZIMExtractor

    zim = Path(zim_path)
    click.echo(f"{Fore.CYAN}🔍 Descobrindo padrões em {zim.name}...{Style.RESET_ALL}")

    extractor = ZIMExtractor(str(zim))
    articles = []
    for art in extractor.yield_articles():
        html = art.get('html', '')
        if html and len(html) > 200:
            articles.append(html)
        if len(articles) >= samples:
            break

    if not articles:
        click.echo(f"{Fore.RED}❌ Nenhum artigo extraído.{Style.RESET_ALL}")
        return

    click.echo(f"   📊 Artigos para descoberta: {len(articles)}")

    store = PatternStore(out)
    store.discover_from_articles(articles)
    store.save()

    click.echo(f"\n{Fore.GREEN}✅ PatternStore salvo: {out}{Style.RESET_ALL}")
    click.echo(f"   📐 Template: {'sim' if store.has_template else 'não'}")
    click.echo(f"   🎨 CSS patterns: {store.css_count}")
    click.echo(f"   📝 Line patterns: {store.line_count}")

@cli.command('integrity')
@click.argument('query')
@click.option('--db', default='data/thoth_chem.db')
@click.option('--zim', default=None, help='ZIM original para comparação.')
def integrity(query, db, zim):
    """🔬 Mede a porcentagem de conteúdo preservado vs original."""
    import sqlite3
    import zstandard as zstd
    from src.houses.thoth_engine.pattern_codec import decompress as pattern_decompress

    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row

    # Busca o artigo
    from src.houses.benzaiten_gui.handlers import _fts_safe
    match_q = _fts_safe(query)
    row = conn.execute("""
        SELECT a.id, a.title, a.compressed_content, a.raw_size
        FROM articles_fts f JOIN articles a ON a.id = f.rowid
        WHERE articles_fts MATCH ? LIMIT 1
    """, (match_q,)).fetchone()

    if not row:
        click.echo(f"❌ Artigo não encontrado: {query}")
        return

    # Descomprime
    parent = Path(db).parent
    dict_cands = sorted((parent / "dicts").glob("*.zdict"))
    if dict_cands:
        dict_obj = zstd.ZstdCompressionDict(dict_cands[0].read_bytes())
        dctx = zstd.ZstdDecompressor(dict_data=dict_obj)
    else:
        dctx = zstd.ZstdDecompressor()

    content = pattern_decompress(row['compressed_content'], dctx)
    stored_chars = len(content)

    click.echo(f"\n{'═' * 60}")
    click.echo(f"🔬 INTEGRIDADE: {row['title']}")
    click.echo(f"{'═' * 60}")
    click.echo(f"   📦 raw_size no DB    : {row['raw_size']} bytes")
    click.echo(f"   📝 chars descomprimidos: {stored_chars}")
    click.echo(f"   📏 chars vs raw_size  : {stored_chars / row['raw_size'] * 100:.1f}%")

    # Se ZIM fornecido, compara com original
    if zim and Path(zim).exists():
        from src.houses.thoth_engine.extractor import ZIMExtractor
        ext = ZIMExtractor(zim)
        for art in ext.yield_articles():
            if art['title'] == row['title']:
                original_html_len = len(art['html'])
                original_text_len = len(art.get('clean_text', ''))
                click.echo(f"\n   📄 ZIM original:")
                click.echo(f"      HTML: {original_html_len} chars")
                click.echo(f"      Clean text: {original_text_len} chars")
                click.echo(f"      Preservação: {stored_chars / original_text_len * 100:.1f}%")
                if stored_chars < original_text_len:
                    lost = original_text_len - stored_chars
                    click.echo(f"      ⚠️  PERDA: {lost} chars ({lost / original_text_len * 100:.1f}%)")
                break

    # Mostra os últimos 200 chars para verificar se está cortado
    click.echo(f"\n   📋 Últimos 200 chars do conteúdo:")
    click.echo(f"   {content[-200:]}")
    click.echo(f"{'═' * 60}\n")

    conn.close()

@cli.command()
@click.option('--db', default='data/thoth_zstd_v8.db', help='Banco primário.')
def gui(db):
    """🖥️ Abre a interface gráfica."""
    from src.houses.benzaiten_gui.thoth_window import ThothWindow
    win = ThothWindow(db_path=db)
    win.run()

@cli.group()
def typhon():
    """🌀 [TYPHON] Diagnóstico consolidado para escala rápida."""
    pass


@typhon.command('check')
@click.option('--db', default=None, help='Banco específico (auto-descobre se omitido).')
def typhon_check(db):
    """🔍 Verificação rápida de integridade."""
    from src.houses.typhon_chaos.consolidated import check
    if db:
        check(db)
    else:
        data_dir = PROJECT_ROOT / "data"
        for db_file in sorted(data_dir.glob("*.db")):
            if db_file.stat().st_size > 0:
                check(str(db_file))


@typhon.command('chaos')
def typhon_chaos():
    """💉 Engenharia de caos (injectors)."""
    from src.houses.typhon_chaos.consolidated import chaos
    chaos()


@typhon.command('probe')
def typhon_probe():
    """🔬 Censo de três vias (ZIM → Correia → Hades)."""
    from src.houses.typhon_chaos.consolidated import probe
    probe()


@typhon.command('tree')
def typhon_tree():
    """🌳 Árvore de falhas declarativa."""
    from src.houses.typhon_chaos.consolidated import tree
    tree()


@typhon.command('report')
@click.option('--db', default=None, help='Banco específico.')
def typhon_report(db):
    """📋 Relatório completo (tudo junto)."""
    from src.houses.typhon_chaos.consolidated import report
    report(db)

@cli.command('rebuild-zstd')
@click.option(
    '--source',
    required=True,
    type=click.Path(exists=True, dir_okay=False),
)
@click.option(
    '--output',
    required=True,
    type=click.Path(dir_okay=False),
)
@click.option(
    '--source-dict',
    required=True,
    type=click.Path(exists=True, dir_okay=False),
)
@click.option(
    '--target-dict',
    required=True,
    type=click.Path(exists=True, dir_okay=False),
)
@click.option(
    '--level',
    default=19,
    type=click.IntRange(1, 22),
    show_default=True,
)
@click.option(
    '--batch',
    default=500,
    type=click.IntRange(min=1),
    show_default=True,
)
def rebuild_zstd_cmd(
    source,
    output,
    source_dict,
    target_dict,
    level,
    batch,
):
    """Reconstrói uma cópia do banco usando Zstd."""

    from src.houses.thoth_engine.zstd_rebuilder import (
        rebuild_zstd,
    )

    try:
        result = rebuild_zstd(
            source=source,
            output=output,
            source_dict=source_dict,
            target_dict=target_dict,
            level=level,
            batch_size=batch,
        )

    except Exception as exc:
        raise click.ClickException(str(exc)) from exc

    old_size = result["old_bytes"]
    new_size = result["new_bytes"]
    raw_size = result["raw_bytes"]

    mib = 1024 * 1024

    saving = (
        (old_size - new_size) / old_size * 100
        if old_size else 0
    )

    click.echo("\n=== RELATÓRIO ZSTD ===")
    click.echo(f"Artigos: {result['articles']}")
    click.echo(f"Nível: {result['level']}")
    click.echo(f"Raw: {raw_size / mib:.2f} MiB")
    click.echo(f"Anterior: {old_size / mib:.2f} MiB")
    click.echo(f"Novo: {new_size / mib:.2f} MiB")
    click.echo(f"Economia adicional: {saving:.2f}%")

    click.echo(
        f"FTS antes: {result['fts_before']}"
    )

    click.echo(
        f"FTS depois: {result['fts_after']}"
    )

    click.echo(f"Tempo: {result['elapsed']:.2f}s")
    click.echo(f"Destino: {result['output']}")
    click.echo("Reconstrução concluída.")


@cli.command('index-many')
@click.argument('zim_paths', nargs=-1, required=True, type=click.Path(exists=True, dir_okay=False))
@click.option('--out', required=True, type=click.Path(file_okay=False), help='Diretório de saída e manifesto.')
@click.option('--dict', 'dict_paths', multiple=True, type=click.Path(exists=True, dir_okay=False),
              help='Um dicionário por ZIM, na mesma ordem; omita para Zstd puro.')
@click.option('--batch', default=2000, type=click.IntRange(min=1), show_default=True)
def index_many(zim_paths, out, dict_paths, batch):
    """Indexa vários ZIMs sequencialmente, com um banco por fonte."""
    from src.houses.thoth_engine.multi_zim import run_many
    try:
        failures = run_many(zim_paths, out, batch=batch,
                            dictionaries=dict_paths or None)
    except (OSError, ValueError, RuntimeError) as exc:
        raise click.ClickException(str(exc)) from exc
    for path, error in failures:
        click.echo(f"Falha: {path}: {error}", err=True)
    if failures:
        raise click.ClickException("Há fontes com falha; consulte manifest.json.")
    click.echo(f"Concluído. Manifesto: {Path(out) / 'manifest.json'}")


register_update_commands(cli)


if __name__ == '__main__':
    cli()