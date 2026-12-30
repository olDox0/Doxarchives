# experiments/poc_css_patterns.py
"""
PoC Fase 1 — Pattern Macro para CSS Inline Repetido (v2).
==========================================================
Correcoes vs v1:
  - Padroes armazenam o bloco <style>...</style> COMPLETO (nao so o inner)
  - Encode substitui o match inteiro por marcador
  - Decode expande marcador para o bloco completo -> round-trip perfeito

Uso:
    python experiments/poc_css_patterns.py --zim data/zim/wikipedia_pt_computer_maxi_2026-01.zim --sample 500
"""
import re
import sys
import os
import time
import hashlib
import struct
import argparse
from collections import Counter, defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import zstandard as zstd


# =========================================================================
#  EXTRACAO
# =========================================================================

def extract_articles(zim_path: str, sample: int, seed: int):
    """Extrai artigos do ZIM usando o ZIMExtractor do Thotharchive."""
    import random
    rng = random.Random(seed)

    print(f"   Extraindo de {Path(zim_path).name}...")
    
    try:
        from src.houses.thoth_engine.extractor import ZIMExtractor
    except ImportError as e:
        print(f"   ERRO: Import do ZIMExtractor falhou: {e}")
        sys.exit(1)

    extractor = ZIMExtractor(zim_path)
    all_articles = []
    count = 0

    for art in extractor.yield_articles():
        count += 1
        html = art.get("html") or art.get("raw_html") or art.get("content")
        if not html:
            html = art.get("clean_text", "")

        if html and len(html) > 200:
            all_articles.append({
                "title": art.get("title", "?"),
                "path": art.get("path", "?"),
                "html": html,
            })

        if count % 500 == 0:
            print(f"      Escaneados: {count}, validos: {len(all_articles)}")

        if len(all_articles) >= sample * 3:
            break

    if len(all_articles) > sample:
        selected = rng.sample(all_articles, sample)
    else:
        selected = all_articles

    html_count = sum(
        1 for a in selected
        if re.search(r'<style[^>]*>', a["html"])
    )
    print(f"   Artigos extraidos: {len(selected)} ({html_count} com <style>)")
    return selected


# =========================================================================
#  DESCOBERTA DE PADROES
# =========================================================================

# Regex que captura o bloco COMPLETO <style>...</style>
STYLE_BLOCK_RE = re.compile(r'<style[^>]*>(.*?)</style>', re.DOTALL)


def extract_style_blocks_full(html: str) -> list[tuple[str, str]]:
    """
    Extrai blocos <style>...completos</style>.
    Retorna lista de (full_match, inner_content).
    """
    results = []
    for m in STYLE_BLOCK_RE.finditer(html):
        full = m.group(0)       # <style>...</style> inteiro
        inner = m.group(1)      # apenas o conteudo interno
        if len(inner.strip()) > 50:
            results.append((full, inner))
    return results


def discover_patterns(articles: list, min_articles: int = 3) -> dict:
    """
    Descobre blocos <style> que se repetem entre artigos.
    O matching e feito no conteudo INTERNO normalizado,
    mas o padrao armazena o bloco COMPLETO <style>...</style>.
    
    Retorna:
        patterns: {pattern_id: {"full_block": str, "inner_normalized": str,
                                 "article_count": int, ...}}
    """
    # hash do conteudo interno normalizado -> info
    hash_to_info = {}

    for i, art in enumerate(articles):
        blocks = extract_style_blocks_full(art["html"])
        seen_in_article = set()

        for full_block, inner in blocks:
            inner_norm = re.sub(r'\s+', ' ', inner).strip()
            h = hashlib.sha256(inner_norm.encode("utf-8")).hexdigest()[:16]

            if h in seen_in_article:
                continue
            seen_in_article.add(h)

            if h not in hash_to_info:
                hash_to_info[h] = {
                    "full_block": full_block,
                    "inner_normalized": inner_norm,
                    "articles": set(),
                    "occurrences": 0,
                    "bytes_per_article": len(full_block.encode("utf-8")),
                }
            hash_to_info[h]["articles"].add(i)
            hash_to_info[h]["occurrences"] += 1

    # Filtrar padroes com >= min_articles
    patterns = {}
    pid = 0
    for h, info in hash_to_info.items():
        if len(info["articles"]) >= min_articles:
            patterns[pid] = {
                "hash": h,
                "full_block": info["full_block"],
                "inner_normalized": info["inner_normalized"],
                "article_count": len(info["articles"]),
                "total_occurrences": info["occurrences"],
                "bytes_per_article": info["bytes_per_article"],
                "total_bytes": info["bytes_per_article"] * info["occurrences"],
            }
            pid += 1

    return patterns


# =========================================================================
#  CODEC: ENCODE / DECODE
# =========================================================================

MARKER_RE = re.compile(r'<!-- PMX:(\d+) -->')
MARKER_FMT = "<!-- PMX:{pid} -->"

# PMX = Pattern Macro eXchange (prefixo compacto)


def encode_article(html: str, patterns: dict) -> str:
    """
    Substitui blocos <style>...</style> repetidos por marcadores compactos.
    Matching: compara conteudo INTERNO normalizado.
    Substituicao: substitui o bloco COMPLETO <style>...</style>.
    """
    result = html

    for pid, info in patterns.items():
        target_norm = info["inner_normalized"]
        marker = MARKER_FMT.format(pid=pid)

        def make_replacer(target_norm, marker):
            """Evita closure bug: captura valores por copia."""
            def replacer(m):
                inner = m.group(1).strip()
                inner_norm = re.sub(r'\s+', ' ', inner).strip()
                if inner_norm == target_norm:
                    return marker
                return m.group(0)
            return replacer

        result = STYLE_BLOCK_RE.sub(
            make_replacer(target_norm, marker),
            result,
        )

    return result


def decode_article(encoded_html: str, pattern_table: dict) -> str:
    """
    Expande marcadores <!-- PMX:N --> para o bloco <style>...</style> completo.
    """
    def expand_marker(m):
        pid = int(m.group(1))
        if pid in pattern_table:
            return pattern_table[pid]
        return m.group(0)

    return MARKER_RE.sub(expand_marker, encoded_html)


# =========================================================================
#  SERIALIZACAO DA PATTERN TABLE
# =========================================================================

MAGIC = b"PMX1"


def serialize_pattern_table(patterns: dict) -> bytes:
    """
    Formato:
      magic "PMX1" (4B) + count (2B)
      Para cada: pid (2B) + full_block_len (4B) + full_block (UTF-8)
    """
    parts = [MAGIC, struct.pack("<H", len(patterns))]
    for pid, info in sorted(patterns.items()):
        block_bytes = info["full_block"].encode("utf-8")
        parts.append(struct.pack("<H", pid))
        parts.append(struct.pack("<I", len(block_bytes)))
        parts.append(block_bytes)
    return b"".join(parts)


def deserialize_pattern_table(data: bytes) -> dict:
    """
    Retorna: {pid: full_block_str}
    """
    offset = 0
    assert data[offset:offset + 4] == MAGIC
    offset += 4
    count = struct.unpack_from("<H", data, offset)[0]
    offset += 2

    table = {}
    for _ in range(count):
        pid = struct.unpack_from("<H", data, offset)[0]
        offset += 2
        blen = struct.unpack_from("<I", data, offset)[0]
        offset += 4
        table[pid] = data[offset:offset + blen].decode("utf-8")
        offset += blen
    return table


# =========================================================================
#  COMPRESSAO
# =========================================================================

def build_zstd_contexts(dict_path: Path = None):
    dict_obj = None
    if dict_path and dict_path.exists():
        with open(dict_path, "rb") as f:
            dict_obj = zstd.ZstdCompressionDict(f.read())

    compressors = {}
    for level in [9, 19]:
        kw = {"level": level}
        if dict_obj:
            kw["dict_data"] = dict_obj
        compressors[level] = zstd.ZstdCompressor(**kw)

    decomp_kw = {}
    if dict_obj:
        decomp_kw["dict_data"] = dict_obj
    dctx = zstd.ZstdDecompressor(**decomp_kw)

    return compressors, dctx


def find_dict(db_path: Path = None) -> Path:
    search_dirs = []
    if db_path:
        search_dirs.append(db_path.parent)
    search_dirs.append(PROJECT_ROOT / "data")

    for d in search_dirs:
        for name in [
            "thoth_dictionary.zdict",
            "wikipedia_pt_computer_maxi_2026-01.zdict",
            "thoth_zstd_v8.zdict",
        ]:
            p = d / name
            if p.exists():
                return p
        dicts = list(d.glob("*.zdict"))
        if dicts:
            return dicts[0]
    return None


# =========================================================================
#  MAIN
# =========================================================================

def main():
    parser = argparse.ArgumentParser(
        description="PoC Fase 1 v2: Pattern Macro para CSS Inline"
    )
    parser.add_argument("--zim", required=True, help="Arquivo .zim")
    parser.add_argument("--sample", type=int, default=500)
    parser.add_argument("--min-articles", type=int, default=10,
                        help="Minimo de artigos para considerar um padrao")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--db", default="data/thoth_zstd_v8.db")
    parser.add_argument("--no-validate", action="store_true",
                        help="Pular validacao de round-trip")
    args = parser.parse_args()

    print("=" * 70)
    print("  PoC FASE 1 v2: PATTERN MACRO PARA CSS INLINE")
    print("=" * 70)
    print()

    # ---- EXTRAIR ----
    print("FASE 1: Extraindo artigos...")
    articles = extract_articles(args.zim, args.sample, args.seed)
    if not articles:
        print("ERRO: Nenhum artigo extraido.")
        sys.exit(1)
    print()

    # ---- DESCOBRIR PADROES ----
    print("FASE 2: Descobrindo padroes CSS repetidos...")
    t0 = time.perf_counter()
    patterns = discover_patterns(articles, min_articles=args.min_articles)
    discovery_time = time.perf_counter() - t0
    print(f"   Tempo: {discovery_time:.1f}s")
    print()

    if not patterns:
        print(f"   Nenhum padrao com min_articles={args.min_articles}.")
        print(f"   Tente --min-articles 3.")
        sys.exit(0)

    # Rankear por economia total
    ranked = sorted(
        patterns.items(),
        key=lambda x: x[1]["total_bytes"],
        reverse=True,
    )

    # ---- RELATORIO ----
    print("-" * 70)
    print("  PADROES CSS DESCOBERTOS")
    print("-" * 70)
    print()
    print(f"  {'#':<4} {'ARTIGOS':<10} {'BYTES/BLOCO':<14} {'BYTES TOTAL':<14} {'HASH'}")

    total_pattern_bytes = 0
    table_bytes = 0
    for rank, (pid, info) in enumerate(ranked, 1):
        total_pattern_bytes += info["total_bytes"]
        table_bytes += info["bytes_per_article"]
        print(
            f"  {rank:<4} {info['article_count']:<10} "
            f"{info['bytes_per_article']:<14} "
            f"{info['total_bytes'] / 1024:<14.1f} "
            f"{info['hash'][:12]}"
        )
        preview = info["inner_normalized"][:80]
        if len(info["inner_normalized"]) > 80:
            preview += "..."
        print(f"       {preview}")

    print()
    print(f"  Total de padroes          : {len(patterns)}")
    print(f"  Total bytes nos padroes   : {total_pattern_bytes / 1024:.0f} KB")
    print(f"  Tamanho da pattern table  : {table_bytes / 1024:.1f} KB (1x)")
    print()

    # ---- ENCODE ----
    print("FASE 3: Encode (substituindo padroes por tokens)...")
    t0 = time.perf_counter()

    originals = [a["html"] for a in articles]
    encoded_articles = []
    substitutions_total = 0
    bytes_before = 0
    bytes_after = 0

    for html in originals:
        encoded = encode_article(html, patterns)
        markers = len(MARKER_RE.findall(encoded))
        substitutions_total += markers
        bytes_before += len(html.encode("utf-8"))
        bytes_after += len(encoded.encode("utf-8"))
        encoded_articles.append(encoded)

    encode_time = time.perf_counter() - t0
    savings = bytes_before - bytes_after
    savings_pct = savings / max(bytes_before, 1) * 100

    print(f"   Tempo: {encode_time:.1f}s")
    print(f"   Artigos: {len(encoded_articles)}")
    print(f"   Substituicoes: {substitutions_total}")
    print(f"   Antes : {bytes_before / 1024 / 1024:.2f} MB")
    print(f"   Depois: {bytes_after / 1024 / 1024:.2f} MB")
    print(f"   Economia pre-Zstd: {savings / 1024:.0f} KB ({savings_pct:.1f}%)")
    print()

    # ---- ROUND-TRIP ----
    if not args.no_validate:
        print("FASE 4: Validando round-trip...")
        t0 = time.perf_counter()

        pattern_table = {pid: info["full_block"] for pid, info in patterns.items()}

        ok = 0
        fail = 0
        fail_examples = []

        for i, (original, encoded) in enumerate(zip(originals, encoded_articles)):
            decoded = decode_article(encoded, pattern_table)
            if decoded == original:
                ok += 1
            else:
                fail += 1
                if len(fail_examples) < 5:
                    # Achar primeira diferenca
                    min_len = min(len(original), len(decoded))
                    diff_pos = None
                    for j in range(min_len):
                        if original[j] != decoded[j]:
                            diff_pos = j
                            break
                    if diff_pos is None:
                        diff_pos = min_len

                    ctx_start = max(0, diff_pos - 20)
                    ctx_end = min(len(original), diff_pos + 20)
                    orig_ctx = repr(original[ctx_start:ctx_end])
                    dec_ctx = repr(decoded[ctx_start:ctx_end])

                    fail_examples.append(
                        f"Artigo {i} ('{articles[i]['title']}'): "
                        f"pos {diff_pos}, "
                        f"len orig={len(original)} dec={len(decoded)}\n"
                        f"      orig: {orig_ctx}\n"
                        f"      dec : {dec_ctx}"
                    )

        rt_time = time.perf_counter() - t0
        print(f"   Tempo: {rt_time:.1f}s")
        print(f"   OK  : {ok}/{len(articles)}")
        print(f"   FALHA: {fail}/{len(articles)}")

        if fail > 0:
            print()
            print("   EXEMPLOS DE FALHA:")
            for ex in fail_examples:
                print(f"      {ex}")
            print()
            print("   >>> CORRIGIR ANTES DE PROSSEGUIR.")
            sys.exit(1)
        else:
            print()
            print("   >>> ROUND-TRIP 100% VALIDADO. Codec e lossless.")
        print()

    # ---- COMPRESSAO ----
    print("FASE 5: Compressao comparativa...")

    dict_path = find_dict(Path(args.db))
    if dict_path:
        print(f"   Dicionario Zstd: {dict_path.name}")
    else:
        print("   Dicionario Zstd: NENHUM")

    compressors, dctx = build_zstd_contexts(dict_path)
    pattern_table_bytes = serialize_pattern_table(patterns)
    print(f"   Pattern table: {len(pattern_table_bytes)} bytes")
    print()

    cenarios = {
        "Original Zstd-9": {
            "level": 9, "use_patterns": False, "articles": originals,
        },
        "Original Zstd-19": {
            "level": 19, "use_patterns": False, "articles": originals,
        },
        "Pattern+Zstd-9": {
            "level": 9, "use_patterns": True, "articles": encoded_articles,
        },
        "Pattern+Zstd-19": {
            "level": 19, "use_patterns": True, "articles": encoded_articles,
        },
    }

    results = {}
    for nome, cfg in cenarios.items():
        cctx = compressors[cfg["level"]]
        total_raw = 0
        total_compressed = 0
        t0 = time.perf_counter()

        for html in cfg["articles"]:
            raw = html.encode("utf-8")
            total_raw += len(raw)
            total_compressed += len(cctx.compress(raw))

        elapsed = time.perf_counter() - t0
        overhead = len(pattern_table_bytes) if cfg["use_patterns"] else 0
        total_with_overhead = total_compressed + overhead

        results[nome] = {
            "raw": total_raw,
            "compressed": total_compressed,
            "overhead": overhead,
            "total": total_with_overhead,
            "ratio": total_compressed / max(total_raw, 1) * 100,
            "ratio_oh": total_with_overhead / max(total_raw, 1) * 100,
            "time": elapsed,
        }

    # Tabela
    print("-" * 78)
    print(f"  {'CENARIO':<22} {'CRUA':<10} {'COMPR.':<10} {'%':<7} "
          f"{'+OVERHEAD':<10} {'%':<7} {'TEMPO'}")
    print("-" * 78)

    base = results["Original Zstd-9"]

    for nome, r in results.items():
        diff = ""
        if nome != "Original Zstd-9":
            saving = base["total"] - r["total"]
            pct = saving / max(base["total"], 1) * 100
            diff = f" ({pct:+.1f}%)"

        print(
            f"  {nome:<22} "
            f"{r['raw'] / 1024 / 1024:<10.2f} "
            f"{r['compressed'] / 1024 / 1024:<10.2f} "
            f"{r['ratio']:<7.1f} "
            f"{r['total'] / 1024 / 1024:<10.2f} "
            f"{r['ratio_oh']:<7.1f} "
            f"{r['time']:.1f}s{diff}"
        )

    print("-" * 78)
    print()

    # ---- GANHO REAL ----
    print("=" * 70)
    print("  GANHO REAL")
    print("=" * 70)
    print()

    orig9 = results["Original Zstd-9"]["total"]
    orig19 = results["Original Zstd-19"]["total"]
    patt9 = results["Pattern+Zstd-9"]["total"]
    patt19 = results["Pattern+Zstd-19"]["total"]

    def vs_base(label, val):
        s = orig9 - val
        p = s / max(orig9, 1) * 100
        print(f"  {label:<30} {val / 1024 / 1024:.2f} MB  "
              f"(economia: {s / 1024:.0f} KB = {p:.1f}%)")

    print(f"  Baseline (Original Zstd-9)   : {orig9 / 1024 / 1024:.2f} MB")
    print()
    vs_base("Pattern+Zstd-9", patt9)
    vs_base("Original Zstd-19", orig19)
    vs_base("Pattern+Zstd-19", patt19)
    print()

    # Extrapolacao
    n = len(articles)
    est_total = 12754
    if n > 0:
        scale = est_total / n
        s9 = results["Original Zstd-9"]["total"] * scale / 1024 / 1024
        p19 = patt19 * scale / 1024 / 1024
        diff_mb = (orig9 - patt19) * scale / 1024 / 1024
        print(f"  EXTRAPOLACAO ({est_total} artigos):")
        print(f"    Original Zstd-9 : ~{s9:.1f} MB")
        print(f"    Pattern+Zstd-19 : ~{p19:.1f} MB")
        print(f"    Economia total  : ~{diff_mb:.1f} MB")
    print()

    # ---- TOP PADROES ----
    print("-" * 70)
    print("  TOP PADROES POR ECONOMIA NO BANCO INTEIRO")
    print("-" * 70)
    for rank, (pid, info) in enumerate(ranked[:5], 1):
        est = info["bytes_per_article"] * est_total
        print(f"    {rank}. ~{info['article_count'] * scale:.0f} artigos x "
              f"{info['bytes_per_article']} B = ~{est / 1024 / 1024:.1f} MB")
        preview = info["inner_normalized"][:75]
        if len(info["inner_normalized"]) > 75:
            preview += "..."
        print(f"       {preview}")
    print()

    # ---- VEREDICTO ----
    ganho_pct = (orig9 - patt19) / max(orig9, 1) * 100
    if ganho_pct > 10:
        v = "EXCELENTE. Ganho real e significativo sobre Zstd puro."
    elif ganho_pct > 5:
        v = "BOM. Ganho consistente, justifica implementacao."
    elif ganho_pct > 2:
        v = "MODERADO. Ganho existe mas pode nao justificar complexidade."
    else:
        v = "INSUFICIENTE. Zstd+dict ja captura esta redundancia."

    print(f"  >>> {v}")
    print(f"  >>> Proximo passo: Fase 2 (tokenizacao de tags HTML repetidas)")
    print()


if __name__ == "__main__":
    main()