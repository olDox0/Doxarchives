# experiments/dict_roi_eval.py
"""
Experimento A3 — Avaliacao de ROI do Dicionario Zstd.
Compara: Zstd puro vs Zstd+dict.
Le somente. Nao modifica o banco.

Uso:
    python experiments/dict_roi_eval.py --db data/thoth.db --sample 2000
"""
import sqlite3
import sys
import time
import argparse
from pathlib import Path

try:
    import zstandard as zstd
except ImportError:
    print("ERRO: pip install zstandard")
    sys.exit(1)


def load_dict(dict_path: Path):
    with open(dict_path, "rb") as f:
        return zstd.ZstdCompressionDict(f.read())


def find_dict(db_path: Path) -> Path:
    parent = db_path.parent
    for name in [
        "thoth_dictionary.zdict",
        "wikipedia_pt_computer_maxi_2026-01.zdict",
        "thoth_zstd_v8.zdict",
    ]:
        p = parent / name
        if p.exists():
            return p
    dicts = list(parent.glob("*.zdict"))
    if dicts:
        return dicts[0]
    return None


def main():
    parser = argparse.ArgumentParser(description="A3: ROI do Dicionario")
    parser.add_argument("--db", default="data/thoth_zstd_v8.db", help="Caminho do banco")
    parser.add_argument("--sample", type=int, default=2000, help="Qtd de artigos")
    parser.add_argument("--level", type=int, default=19, help="Nivel Zstd")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"ERRO: Banco nao encontrado: {db_path}")
        sys.exit(1)

    dict_path = find_dict(db_path)
    if not dict_path:
        print("ERRO: Nenhum .zdict encontrado na pasta do banco.")
        print("   Coloque o dicionario na mesma pasta do banco ou renomeie.")
        sys.exit(1)

    dict_obj = load_dict(dict_path)
    dict_size = dict_path.stat().st_size

    print(f"Banco      : {db_path}")
    print(f"Dicionario : {dict_path}")
    print(f"Tam. dict  : {dict_size / 1024:.1f} KB")
    print(f"Nivel      : {args.level}")
    print(f"Amostra    : {args.sample}")
    print()

    # Contextos
    cctx_with = zstd.ZstdCompressor(level=args.level, dict_data=dict_obj)
    cctx_without = zstd.ZstdCompressor(level=args.level)
    dctx_with = zstd.ZstdDecompressor(dict_data=dict_obj)
    dctx_without = zstd.ZstdDecompressor()

    # Coletar artigos
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        """SELECT id, title, compressed_content, raw_size
           FROM articles
           WHERE compressed_content IS NOT NULL
             AND length(compressed_content) > 100
           ORDER BY RANDOM()
           LIMIT ?""",
        (args.sample,),
    ).fetchall()
    conn.close()

    if not rows:
        print("ERRO: Nenhum artigo encontrado.")
        sys.exit(1)

    print(f"Artigos coletados: {len(rows)}")
    print()

    total_raw = 0
    total_with = 0
    total_without = 0
    dict_helps = 0
    dict_hurts = 0
    same = 0
    decompress_fail = 0

    for i, (aid, title, compressed, raw_sz) in enumerate(rows):
        # Descomprimir com o compressor atual (que pode ter dict)
        try:
            decompressed = dctx_with.decompress(compressed)
        except Exception:
            try:
                decompressed = dctx_without.decompress(compressed)
            except Exception:
                decompress_fail += 1
                continue

        raw_len = len(decompressed)
        total_raw += raw_len

        sz_with = len(cctx_with.compress(decompressed))
        sz_without = len(cctx_without.compress(decompressed))

        total_with += sz_with
        total_without += sz_without

        if sz_with < sz_without:
            dict_helps += 1
        elif sz_with > sz_without:
            dict_hurts += 1
        else:
            same += 1

        if (i + 1) % 500 == 0:
            print(f"   Processados: {i + 1}/{len(rows)}")

    n = len(rows) - decompress_fail

    print()
    print("=" * 70)
    print("  EXPERIMENTO A3: ROI DO DICIONARIO ZSTD")
    print("=" * 70)
    print()
    print(f"  Artigos analisados  : {n}")
    print(f"  Descompressao falhou: {decompress_fail}")
    print()
    print(f"  Dicionario          : {dict_path.name}")
    print(f"  Tamanho do dict     : {dict_size / 1024:.1f} KB")
    print(f"  Nivel Zstd          : {args.level}")
    print()

    print("-" * 70)
    print(f"  {'CENARIO':<22} {'TAMANHO TOTAL':<16} {'RATIO':<10} {'MEDIA/ARTIGO'}")
    print("-" * 70)

    ratio_with = total_with / max(total_raw, 1) * 100
    ratio_without = total_without / max(total_raw, 1) * 100
    avg_with = total_with / max(n, 1)
    avg_without = total_without / max(n, 1)

    print(f"  {'Com dict':<22} {total_with / 1024 / 1024:.2f} MB{'':<8} {ratio_with:.1f}%{'':<6} {avg_with / 1024:.2f} KB")
    print(f"  {'Sem dict':<22} {total_without / 1024 / 1024:.2f} MB{'':<8} {ratio_without:.1f}%{'':<6} {avg_without / 1024:.2f} KB")
    print("-" * 70)
    print()

    diff_bytes = total_without - total_with
    diff_kb = diff_bytes / 1024
    diff_pct = diff_bytes / max(total_without, 1) * 100
    net_bytes = diff_bytes - dict_size
    net_kb = net_bytes / 1024
    payback = diff_bytes / max(dict_size, 1)

    print(f"  DICT AJUDA EM  : {dict_helps}/{n} artigos ({dict_helps / max(n, 1) * 100:.1f}%)")
    print(f"  DICT PREJUDICA : {dict_hurts}/{n} artigos ({dict_hurts / max(n, 1) * 100:.1f}%)")
    print(f"  IGUAIS          : {same}/{n} artigos")
    print()
    print(f"  ECONOMIA BRUTA  : {diff_kb:+.1f} KB ({diff_pct:+.2f}%)")
    print(f"  CUSTO DO DICT   : {dict_size / 1024:.1f} KB (no tar/container)")
    print(f"  ECONOMIA LIQUIDA: {net_kb:+.1f} KB")
    print(f"  PAYBACK         : {payback:.1f}x")
    print()

    if net_kb > 0 and payback >= 2.0:
        print("  VEREDICTO: DICT PAGA O OVERHEAD. Manter.")
    elif net_kb > 0:
        print("  VEREDICTO: DICT TEM GANHO POSITIVO mas payback baixo.")
        print("             Considerar retreinar com corpus maior ou limpo.")
    else:
        print("  VEREDICTO: DICT NAO PAGA O OVERHEAD. Considerar remover.")
        print("             Ou retreinar com corpus diferente.")
    print()

    # Extrapolacao
    total_in_db = conn.execute if False else None
    conn2 = sqlite3.connect(str(db_path))
    total_in_db = conn2.execute(
        "SELECT COUNT(*) FROM articles WHERE compressed_content IS NOT NULL"
    ).fetchone()[0]
    conn2.close()

    if n > 0:
        scale = total_in_db / n
        est_with = total_with * scale / 1024 / 1024
        est_without = total_without * scale / 1024 / 1024
        est_saving = (est_without - est_with)
        print(f"  EXTRAPOLACAO (banco inteiro, {total_in_db} artigos):")
        print(f"    Com dict   : ~{est_with:.1f} MB")
        print(f"    Sem dict   : ~{est_without:.1f} MB")
        print(f"    Economia   : ~{est_saving:.1f} MB")
    print()


if __name__ == "__main__":
    main()