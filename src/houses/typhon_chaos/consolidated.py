# src/houses/typhon_chaos/consolidated.py
# -*- coding: utf-8 -*-
"""
TYPHON CONSOLIDATED — Diagnóstico unificado para escala rápida.
================================================================
Um único ponto de entrada que orquestra:
  1. check   — integridade rápida (schema, compressão, FTS5)
  2. chaos   — chaos suite (injectors + sensibilidade)
  3. probe   — censo de três vias (ZIM → Correia → Hades)
  4. tree    — árvore de falhas declarativa
  5. report  — relatório completo (tudo junto)

Uso:
  thotharch typhon check --db data/thoth_chem.db
  thotharch typhon chaos
  thotharch typhon probe
  thotharch typhon tree
  thotharch typhon report --db data/thoth_chem.db
"""
import time
import sqlite3
from pathlib import Path
from utils.doxcolors import Fore, Style

_DATA = Path(__file__).resolve().parents[3] / "data"


def check(db_path: str, verbose: bool = True):
    """Diagnóstico rápido de integridade do banco."""
    t0 = time.perf_counter()
    db = Path(db_path)
    issues = []
    checks = 0

    if verbose:
        print(f"\n{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🌀 TYPHON CHECK — {db.name}{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}")

    # 1. Schema
    checks += 1
    try:
        conn = sqlite3.connect(str(db))
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        if 'articles' not in tables:
            issues.append("SCHEMA: tabela 'articles' ausente")
        if 'articles_fts' not in tables:
            issues.append("SCHEMA: tabela 'articles_fts' ausente")
        if verbose:
            ok = 'articles' in tables and 'articles_fts' in tables
            print(f"   {'✅' if ok else '❌'} Schema: {sorted(tables)}")
    except Exception as e:
        issues.append(f"SCHEMA: erro ao abrir DB: {e}")

    # 2. Contagem
    checks += 1
    try:
        count = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        if count == 0:
            issues.append("DATA: banco vazio (0 artigos)")
        if verbose:
            print(f"   {'✅' if count > 0 else '❌'} Artigos: {count}")
    except Exception as e:
        issues.append(f"DATA: erro na contagem: {e}")

    # 3. Compressão (amostra) — com fallback de dicionário
    checks += 1
    try:
        import zstandard as zstd
        row = conn.execute(
            "SELECT compressed_content FROM articles LIMIT 1"
        ).fetchone()
        if row:
            blob = row[0]

            # Tenta localizar o dicionário correspondente
            dctx = None
            dict_found = False
            dict_dir = db.parent / "dicts"
            candidates = []
            if dict_dir.exists():
                candidates = sorted(dict_dir.glob("*.zdict"))
            candidates += sorted(db.parent.glob("*.zdict"))

            for dpath in candidates:
                try:
                    dict_obj = zstd.ZstdCompressionDict(dpath.read_bytes())
                    test_dctx = zstd.ZstdDecompressor(dict_data=dict_obj)
                    text = test_dctx.decompress(blob).decode('utf-8', errors='ignore')
                    if text:
                        dctx = test_dctx
                        dict_found = True
                        break
                except Exception:
                    continue

            # Fallback: sem dicionário
            if not dict_found:
                dctx = zstd.ZstdDecompressor()

            text = dctx.decompress(blob).decode('utf-8', errors='ignore')
            if len(text) == 0:
                issues.append("COMPRESS: descompressão retornou texto vazio")
            if verbose:
                dict_label = f"dict={candidates[0].name}" if dict_found else "sem dict"
                print(f"   {'✅' if text else '❌'} Descompressão: {len(text)} chars ({dict_label})")
    except Exception as e:
        issues.append(f"COMPRESS: falha na descompressão: {e}")

    # 4. FTS5
    checks += 1
    try:
        fts_count = conn.execute("SELECT COUNT(*) FROM articles_fts").fetchone()[0]
        art_count = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        if fts_count != art_count:
            issues.append(f"FTS5: contagem diverge ({fts_count} vs {art_count})")
        if verbose:
            ok = fts_count == art_count
            print(f"   {'✅' if ok else '⚠️'} FTS5: {fts_count} registros")
    except Exception as e:
        issues.append(f"FTS5: erro: {e}")

    # 5. Integridade SQLite
    checks += 1
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if result != 'ok':
            issues.append(f"SQLITE: integrity_check = {result}")
        if verbose:
            print(f"   {'✅' if result == 'ok' else '❌'} SQLite integrity: {result}")
    except Exception as e:
        issues.append(f"SQLITE: {e}")

    conn.close()
    elapsed = (time.perf_counter() - t0) * 1000

    if verbose:
        print(f"\n   ⏱️  {elapsed:.0f}ms | {checks} checks | "
              f"{'✅ ÍNTEGRO' if not issues else f'❌ {len(issues)} problema(s)'}")
        for issue in issues:
            print(f"   🛑 {issue}")
        print(f"{'═' * 60}\n")

    return {"issues": issues, "checks": checks, "elapsed_ms": elapsed}


def chaos(verbose: bool = True):
    """Roda a chaos suite (injectors + sensibilidade)."""
    from .chaos import run_chaos_suite
    if verbose:
        print(f"\n{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🌀 TYPHON CHAOS — Engenharia de Caos{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}")
    run_chaos_suite(verbose=verbose)


def probe(verbose: bool = True):
    """Roda o censo de três vias."""
    from .probes import run_all_probes
    if verbose:
        print(f"\n{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🌀 TYPHON PROBE — Censo de Três Vias{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}")
    achados = run_all_probes(verbose=verbose)
    if not achados and verbose:
        print(f"   ✅ Mundo íntegro — nenhuma evaporação detectada.")
    return achados


def tree(verbose: bool = True):
    """Mostra a árvore de falhas declarativa."""
    from .chaos import print_tree
    if verbose:
        print(f"\n{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🌀 TYPHON TREE — Árvore de Falhas{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}\n")
    print_tree()


def report(db_path: str = None):
    """Relatório completo: check + chaos + probe + tree."""
    t0 = time.perf_counter()
    print(f"\n{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}")
    print(f"{Fore.WHITE}🌀 TYPHON FULL REPORT{Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'═' * 60}{Style.RESET_ALL}")

    # Tree
    tree()

    # Check
    if db_path and Path(db_path).exists():
        check(db_path)
    else:
        # Auto-descobre bancos
        for db_file in sorted(_DATA.glob("*.db")):
            if db_file.stat().st_size > 0:
                check(str(db_file))

    # Chaos
    chaos()

    # Probe
    probe()

    elapsed = time.perf_counter() - t0
    print(f"\n{Fore.GREEN}🌀 TYPHON REPORT concluído em {elapsed:.1f}s{Style.RESET_ALL}")