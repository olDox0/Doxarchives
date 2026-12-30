# experiments/zstd_level_benchmark.py
"""
Experimento A1 — Benchmark de niveis Zstd.
Compara nivel 9 (atual) vs 19 vs 22.
Le somente. Nao modifica o banco.

Uso:
    python experiments/zstd_level_benchmark.py --db data/thoth.db --sample 2000
"""
import sqlite3
import sys
import time
import hashlib
import argparse
from pathlib import Path

try:
    import zstandard as zstd
except ImportError:
    print("ERRO: pip install zstandard")
    sys.exit(1)


def load_dict(dict_path: Path):
    if not dict_path.exists():
        return None
    with open(dict_path, "rb") as f:
        return zstd.ZstdCompressionDict(f.read())


def find_dict(db_path: Path) -> Path:
    """Busca o dicionario na convencacao do Thotharchive."""
    parent = db_path.parent
    for name in [
        "thoth_dictionary.zdict",
        "wikipedia_pt_computer_maxi_2026-01.zdict",
        "thoth_zstd_v8.zdict",
    ]:
        p = parent / name
        if p.exists():
            return p
    # fallback: qualquer .zdict na pasta
    dicts = list(parent.glob("*.zdict"))
    if dicts:
        return dicts[0]
    return None


def main():
    parser = argparse.ArgumentParser(description="A1: Benchmark niveis Zstd")
    parser.add_argument("--db", default="data/thoth_zstd_v8.db", help="Caminho do banco")
    parser.add_argument("--sample", type=int, default=2000, help="Qtd de artigos")
    parser.add_argument("--seed", type=int, default=42, help="Seed para amostragem")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"ERRO: Banco nao encontrado: {db_path}")
        sys.exit(1)

    dict_path = find_dict(db_path)
    print(f"Banco   : {db_path}")
    print(f"Dicionario: {dict_path or 'NENHUM (Zstd puro)'}")
    print(f"Amostra : {args.sample} artigos")
    print()

    # Carregar dicionario
    dict_obj = load_dict(dict_path) if dict_path else None

    # Contextos de descompressao
    if dict_obj:
        dctx = zstd.ZstdDecompressor(dict_data=dict_obj)
    else:
        dctx = zstd.ZstdDecompressor()

    # Contextos de compressao (3 niveis)
    levels = [9, 19, 22]
    cctxs = {}
    for lv in levels:
        kw = {"level": lv}
        if dict_obj:
            kw["dict_data"] = dict_obj
        cctxs[lv] = zstd.ZstdCompressor(**kw)

    # Conectar e amostrar
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row

    # Verificar colunas disponiveis
    cols = [c[1] for c in conn.execute("PRAGMA table_info(articles)").fetchall()]
    has_content = "compressed_content" in cols
    has_raw = "raw_size" in cols
    has_clean = "clean_text" in cols

    if not has_content:
        print("ERRO: tabela 'articles' nao tem coluna 'compressed_content'")
        print(f"   Colunas disponiveis: {cols}")
        sys.exit(1)

    # Amostrar artigos variados (pequenos, medios, grandes)
    print("Coletando amostra estratificada...")
    query = """
        SELECT id, title, compressed_content, raw_size
        FROM articles
        WHERE compressed_content IS NOT NULL
          AND length(compressed_content) > 100
        ORDER BY RANDOM()
        LIMIT ?
    """
    rows = conn.execute(query, (args.sample,)).fetchall()
    conn.close()

    if not rows:
        print("ERRO: Nenhum artigo encontrado no banco.")
        sys.exit(1)

    print(f"Artigos coletados: {len(rows)}")
    print()

    # Descomprimir e recomprimir
    total_original = 0      # tamanho comprimido atual
    total_raw = 0           # tamanho descomprimido
    totals_by_level = {lv: 0 for lv in levels}
    decompress_fail = 0
    roundtrip_ok = {lv: 0 for lv in levels}
    roundtrip_fail = {lv: 0 for lv in levels}
    timings = {lv: [] for lv in levels}

    sizes = []

    for i, row in enumerate(rows):
        compressed = row["compressed_content"]
        raw_size = row["raw_size"] if has_raw and row["raw_size"] else 0
        total_original += len(compressed)

        # Descomprimir
        try:
            decompressed = dctx.decompress(compressed)
        except Exception:
            decompress_fail += 1
            continue

        actual_raw = len(decompressed)
        total_raw += actual_raw
        sizes.append(actual_raw)

        # Recomprimir com cada nivel
        for lv in levels:
            t0 = time.perf_counter()
            recompressed = cctxs[lv].compress(decompressed)
            elapsed = time.perf_counter() - t0
            timings[lv].append(elapsed)

            totals_by_level[lv] += len(recompressed)

            # Round-trip check
            try:
                restored = cctxs[lv].decompress(recompressed)
                if restored == decompressed:
                    roundtrip_ok[lv] += 1
                else:
                    roundtrip_fail[lv] += 1
            except Exception:
                roundtrip_fail[lv] += 1

        # Progresso
        if (i + 1) % 500 == 0:
            print(f"   Processados: {i + 1}/{len(rows)}")

    n = len(rows)
    n_ok = n - decompress_fail
    sizes.sort()

    # ---- RELATORIO ----
    print()
    print("=" * 70)
    print("  EXPERIMENTO A1: BENCHMARK DE NIVEIS ZSTD")
    print("=" * 70)
    print()
    print(f"  Artigos processados    : {n}")
    print(f"  Descompressao falhou   : {decompress_fail}")
    print(f"  Analisados com sucesso : {n_ok}")
    print()
    print(f"  Tamanho medio descomprimido : {total_raw / max(n_ok, 1) / 1024:.1f} KB")
    print(f"  Tamanho total descomprimido : {total_raw / 1024 / 1024:.1f} MB")
    print(f"  Tamanho total atual (niv.9) : {total_original / 1024 / 1024:.1f} MB")
    print()

    if sizes:
        p10 = sizes[int(len(sizes) * 0.1)]
        p50 = sizes[int(len(sizes) * 0.5)]
        p90 = sizes[int(len(sizes) * 0.9)]
        print(f"  Distribuicao de tamanho (descomprimido):")
        print(f"    P10: {p10 / 1024:.1f} KB  |  P50: {p50 / 1024:.1f} KB  |  P90: {p90 / 1024:.1f} KB")
        print()

    print("-" * 70)
    print(f"  {'NIVEL':<8} {'TAMANHO':<14} {'RATIO':<10} {'GANHO vs 9':<14} {'TEMPO MEDIO':<14} {'ROUND-TRIP'}")
    print("-" * 70)

    for lv in levels:
        sz = totals_by_level[lv]
        ratio = sz / max(total_raw, 1) * 100
        gain_vs_9 = ""
        if lv != 9:
            base = totals_by_level[9]
            diff_pct = (base - sz) / max(base, 1) * 100
            diff_kb = (base - sz) / 1024
            gain_vs_9 = f"{diff_pct:+.2f}% ({diff_kb:+.0f} KB)"

        avg_time = (sum(timings[lv]) / max(len(timings[lv]), 1)) * 1000
        rt = f"{roundtrip_ok[lv]}/{roundtrip_ok[lv] + roundtrip_fail[lv]}"
        print(f"  {lv:<8} {sz / 1024 / 1024:.2f} MB{'':<7} {ratio:.1f}%{'':<6} {gain_vs_9:<14} {avg_time:.2f} ms{'':<6} {rt}")

    print("-" * 70)
    print()

    # Extrapolacao para banco inteiro
    if n_ok > 0 and total_original > 0:
        total_articles_query = "SELECT COUNT(*) FROM articles WHERE compressed_content IS NOT NULL"
        # Reabrir para contar
        conn2 = sqlite3.connect(str(db_path))
        total_articles = conn2.execute(total_articles_query).fetchone()[0]
        conn2.close()

        print("  EXTRAPOLACAO (banco inteiro):")
        print(f"    Total de artigos no banco: {total_articles}")
        scale = total_articles / n_ok
        for lv in levels:
            est = totals_by_level[lv] * scale / 1024 / 1024
            print(f"    Nivel {lv}: ~{est:.1f} MB estimado")
        base_est = totals_by_level[9] * scale / 1024 / 1024
        for lv in [19, 22]:
            est = totals_by_level[lv] * scale / 1024 / 1024
            saving = base_est - est
            print(f"    Ganho nivel {lv} vs 9: ~{saving:.1f} MB")
    print()


if __name__ == "__main__":
    main()