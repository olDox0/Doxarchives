# experiments/poc_template_v2.py
"""
PoC Fase 2 — Template Extraction (Prefixo + Sufixo HTML)
=========================================================
Objetivo: Provar que o shell HTML que envolve cada artigo Wikipedia
e quase 100% identico entre todos os artigos, e que extrair esse
template (prefixo + sufixo) gera ganho significativo ALEM do que
a Fase 1 (CSS patterns) ja entrega.

Pipeline:
  1. Extrair artigos HTML do ZIM
  2. Descobrir prefixo e sufixo comuns (linhas identicas)
  3. Para cada artigo: prefixo + conteudo + sufixo
  4. Codec: serializar template unico + conteudos individuais
  5. Decodificar e validar round-trip
  6. Comprimir e comparar: Zstd puro vs Fase1 vs Fase2 vs Fase1+2

Uso:
    python experiments/poc_template_v2.py --zim data/zim/wikipedia_pt_computer_maxi_2026-01.zim --sample 500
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
    import random
    rng = random.Random(seed)

    print(f"   Extraindo de {Path(zim_path).name}...")

    try:
        from src.houses.thoth_engine.extractor import ZIMExtractor
    except ImportError as e:
        print(f"   ERRO: Import falhou: {e}")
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

    html_count = sum(1 for a in selected if "<html" in a["html"])
    print(f"   Artigos extraidos: {len(selected)} ({html_count} com <html>)")
    return selected


# =========================================================================
#  DESCOBERTA DE TEMPLATE (PREFIXO + SUFIXO)
# =========================================================================

def discover_template(articles: list, threshold: float = 0.95) -> dict:
    """
    Descobre prefixo e sufixo comuns entre os HTMLs dos artigos.

    Metodo:
      1. Splitar cada HTML em linhas (preservando o separador)
      2. Para cada posicao no inicio, contar quantos artigos tem
         a mesma linha nessa posicao
      3. O prefixo termina onde < threshold dos artigos coincidem
      4. Repetir do fim para o sufixo

    Retorna:
        {
            "prefix_lines": list[str],   # linhas comuns do inicio
            "suffix_lines": list[str],   # linhas comuns do fim
            "prefix_text": str,          # prefixo como texto
            "suffix_text": str,          # sufixo como texto
            "prefix_bytes": int,
            "suffix_bytes": int,
            "n_articles": int,
            "prefix_match_rate": float,  # % de artigos que matcham 100%
            "suffix_match_rate": float,
        }
    """
    # Splitar em linhas (manter \n)
    split_articles = []
    for art in articles:
        lines = art["html"].splitlines(keepends=True)
        split_articles.append(lines)

    n = len(split_articles)

    # --- PREFIXO ---
    # Para cada posicao i, contar quantos artigos tem a mesma linha em i
    prefix_lines = []
    i = 0
    while True:
        # Coletar a linha i de cada artigo (se existir)
        candidates = []
        for art_lines in split_articles:
            if i < len(art_lines):
                candidates.append(art_lines[i])
            else:
                break

        if len(candidates) < n * threshold:
            break

        # Verificar se todas as linhas na posicao i sao iguais
        first = candidates[0]
        all_same = all(c == first for c in candidates)

        if not all_same:
            break

        prefix_lines.append(first)
        i += 1

    # --- SUFIXO ---
    suffix_lines = []
    j = 0
    while True:
        candidates = []
        for art_lines in split_articles:
            idx = len(art_lines) - 1 - j
            if idx >= 0:
                candidates.append(art_lines[idx])
            else:
                break

        if len(candidates) < n * threshold:
            break

        first = candidates[0]
        all_same = all(c == first for c in candidates)

        if not all_same:
            break

        suffix_lines.append(first)
        j += 1

    # Inverter sufixo (foi coletado de tras para frente)
    suffix_lines.reverse()

    prefix_text = "".join(prefix_lines)
    suffix_text = "".join(suffix_lines)

    # Calcular match rate (quantos artigos batem 100% com o template)
    prefix_match = 0
    suffix_match = 0
    for art in articles:
        html = art["html"]
        if html.startswith(prefix_text):
            prefix_match += 1
        if html.endswith(suffix_text):
            suffix_match += 1

    return {
        "prefix_lines": prefix_lines,
        "suffix_lines": suffix_lines,
        "prefix_text": prefix_text,
        "suffix_text": suffix_text,
        "prefix_bytes": len(prefix_text.encode("utf-8")),
        "suffix_bytes": len(suffix_text.encode("utf-8")),
        "n_articles": n,
        "prefix_match_rate": prefix_match / max(n, 1),
        "suffix_match_rate": suffix_match / max(n, 1),
        "prefix_line_count": len(prefix_lines),
        "suffix_line_count": len(suffix_lines),
    }


def find_template_boundary(template: dict, articles: list) -> dict:
    """
    Analisa onde o template faz match e onde o conteudo comeca/termina.
    Retorna estatisticas sobre o conteudo entre prefixo e sufixo.
    """
    prefix = template["prefix_text"]
    suffix = template["suffix_text"]

    content_sizes = []
    match_both = 0
    match_prefix_only = 0
    match_suffix_only = 0
    match_neither = 0

    for art in articles:
        html = art["html"]
        has_prefix = html.startswith(prefix)
        has_suffix = html.endswith(suffix)

        if has_prefix and has_suffix:
            match_both += 1
            content = html[len(prefix):len(html) - len(suffix)]
            content_sizes.append(len(content.encode("utf-8")))
        elif has_prefix:
            match_prefix_only += 1
        elif has_suffix:
            match_suffix_only += 1
        else:
            match_neither += 1

    return {
        "match_both": match_both,
        "match_prefix_only": match_prefix_only,
        "match_suffix_only": suffix_only if False else match_suffix_only,
        "match_neither": match_neither,
        "content_sizes": content_sizes,
        "content_avg": sum(content_sizes) / max(len(content_sizes), 1),
        "content_min": min(content_sizes) if content_sizes else 0,
        "content_max": max(content_sizes) if content_sizes else 0,
        "template_total": template["prefix_bytes"] + template["suffix_bytes"],
    }


# =========================================================================
#  CODEC: FASE 2 (TEMPLATE) + FASE 1 (CSS PATTERNS)
# =========================================================================

# Marcadores de template
TMARK_PREFIX_RE = re.compile(r'<!-- TMPL:PFX -->')
TMARK_PREFIX_STR = "<!-- TMPL:PFX -->"
TMARK_SUFFIX_RE = re.compile(r'<!-- TMPL:SFX -->')
TMARK_SUFFIX_STR = "<!-- TMPL:SFX -->"

# Marcadores de CSS pattern (Fase 1)
PMARK_RE = re.compile(r'<!-- PMX:(\d+) -->')
PMARK_FMT = "<!-- PMX:{pid} -->"


# --- FASE 1: CSS PATTERNS (copiado da v2) ---

STYLE_BLOCK_RE = re.compile(r'<style[^>]*>(.*?)</style>', re.DOTALL)


def extract_style_blocks_full(html: str) -> list[tuple[str, str]]:
    results = []
    for m in STYLE_BLOCK_RE.finditer(html):
        full = m.group(0)
        inner = m.group(1)
        if len(inner.strip()) > 50:
            results.append((full, inner))
    return results


def discover_css_patterns(articles: list, min_articles: int = 10) -> dict:
    hash_to_info = {}
    for i, art in enumerate(articles):
        blocks = extract_style_blocks_full(art["html"])
        seen = set()
        for full_block, inner in blocks:
            inner_norm = re.sub(r'\s+', ' ', inner).strip()
            h = hashlib.sha256(inner_norm.encode("utf-8")).hexdigest()[:16]
            if h in seen:
                continue
            seen.add(h)
            if h not in hash_to_info:
                hash_to_info[h] = {
                    "full_block": full_block,
                    "inner_normalized": inner_norm,
                    "articles": set(),
                    "bytes_per_article": len(full_block.encode("utf-8")),
                }
            hash_to_info[h]["articles"].add(i)

    patterns = {}
    pid = 0
    for h, info in hash_to_info.items():
        if len(info["articles"]) >= min_articles:
            patterns[pid] = {
                "hash": h,
                "full_block": info["full_block"],
                "inner_normalized": info["inner_normalized"],
                "article_count": len(info["articles"]),
                "bytes_per_article": info["bytes_per_article"],
            }
            pid += 1
    return patterns


def encode_css(html: str, css_patterns: dict) -> str:
    """Fase 1: Substitui blocos <style> repetidos por marcadores."""
    result = html
    for pid, info in css_patterns.items():
        target_norm = info["inner_normalized"]
        marker = PMARK_FMT.format(pid=pid)

        def make_replacer(tn, mk):
            def replacer(m):
                inner = m.group(1).strip()
                if re.sub(r'\s+', ' ', inner).strip() == tn:
                    return mk
                return m.group(0)
            return replacer

        result = STYLE_BLOCK_RE.sub(make_replacer(target_norm, marker), result)
    return result


def decode_css(encoded: str, css_table: dict) -> str:
    """Fase 1 decode: Expande marcadores CSS."""
    def expand(m):
        pid = int(m.group(1))
        return css_table.get(pid, m.group(0))
    return PMARK_RE.sub(expand, encoded)


# --- FASE 2: TEMPLATE ---

def encode_template(html: str, template: dict) -> str:
    """
    Fase 2: Extrair prefixo e sufixo, marcar o conteudo.
    Retorna: <!-- TMPL:PFX -->CONTEUDO<!-- TMPL:SFX -->
    """
    prefix = template["prefix_text"]
    suffix = template["suffix_text"]

    if html.startswith(prefix) and html.endswith(suffix):
        content = html[len(prefix):len(html) - len(suffix)]
        return TMARK_PREFIX_STR + content + TMARK_SUFFIX_STR
    elif html.startswith(prefix):
        # So prefixo bate — cortar prefixo
        content = html[len(prefix):]
        return TMARK_PREFIX_STR + content
    elif html.endswith(suffix):
        # So sufixo bate — cortar sufixo
        content = html[:len(html) - len(suffix)]
        return content + TMARK_SUFFIX_STR
    else:
        # Nenhum bate — retornar como esta
        return html


def decode_template(encoded: str, template: dict) -> str:
    """
    Fase 2 decode: Restaurar prefixo e sufixo ao HTML.
    """
    result = encoded

    # Restaurar prefixo
    if TMARK_PREFIX_RE.search(result):
        result = result.replace(TMARK_PREFIX_STR, template["prefix_text"], 1)

    # Restaurar sufixo (do fim)
    if TMARK_SUFFIX_RE.search(result):
        idx = result.rfind(TMARK_SUFFIX_STR)
        if idx >= 0:
            result = result[:idx] + template["suffix_text"] + result[idx + len(TMARK_SUFFIX_STR):]

    return result


# --- PIPELINE COMPLETO ---

def encode_full(html: str, template: dict, css_patterns: dict,
                phase: int = 2) -> str:
    """
    Encode completo.
    phase=1: so CSS patterns
    phase=2: so template
    phase=3: template + CSS patterns
    """
    result = html

    if phase >= 2:
        result = encode_template(result, template)

    if phase in (1, 3):
        # Para CSS patterns, operamos no conteudo entre os marcadores de template
        # Se phase=3, o template ja foi aplicado — extrair conteudo, aplicar CSS,
        # e recolocar
        if phase == 3 and TMARK_PREFIX_STR in result:
            # Extrair conteudo entre os marcadores
            start = len(TMARK_PREFIX_STR)
            end_marker = result.rfind(TMARK_SUFFIX_STR)
            if end_marker >= 0:
                content = result[start:end_marker]
                content = encode_css(content, css_patterns)
                result = TMARK_PREFIX_STR + content + result[end_marker:]
            else:
                # So tem prefixo (sem sufixo)
                content = result[start:]
                content = encode_css(content, css_patterns)
                result = TMARK_PREFIX_STR + content
        elif phase == 1:
            result = encode_css(result, css_patterns)

    return result


def decode_full(encoded: str, template: dict, css_table: dict,
                phase: int = 2) -> str:
    """Decode completo. Ordem inversa: CSS primeiro, depois template."""
    result = encoded

    if phase in (1, 3):
        result = decode_css(result, css_table)

    if phase >= 2:
        result = decode_template(result, template)

    return result


# =========================================================================
#  SERIALIZACAO
# =========================================================================

TMPL_MAGIC = b"TPL1"


def serialize_template(template: dict) -> bytes:
    """
    Serializa template (prefixo + sufixo).
    Formato:
      magic (4B) + prefix_len (4B) + suffix_len (4B) + prefix + suffix
    """
    prefix_b = template["prefix_text"].encode("utf-8")
    suffix_b = template["suffix_text"].encode("utf-8")
    return (
        TMPL_MAGIC +
        struct.pack("<I", len(prefix_b)) +
        struct.pack("<I", len(suffix_b)) +
        prefix_b +
        suffix_b
    )


def deserialize_template(data: bytes) -> dict:
    """Deserializa template."""
    assert data[:4] == TMPL_MAGIC
    prefix_len = struct.unpack_from("<I", data, 4)[0]
    suffix_len = struct.unpack_from("<I", data, 8)[0]
    prefix_text = data[12:12 + prefix_len].decode("utf-8")
    suffix_text = data[12 + prefix_len:12 + prefix_len + suffix_len].decode("utf-8")
    return {
        "prefix_text": prefix_text,
        "suffix_text": suffix_text,
        "prefix_bytes": len(prefix_text.encode("utf-8")),
        "suffix_bytes": len(suffix_text.encode("utf-8")),
    }


CSS_MAGIC = b"PMX1"


def serialize_css_table(css_patterns: dict) -> bytes:
    parts = [CSS_MAGIC, struct.pack("<H", len(css_patterns))]
    for pid, info in sorted(css_patterns.items()):
        block_b = info["full_block"].encode("utf-8")
        parts.append(struct.pack("<H", pid))
        parts.append(struct.pack("<I", len(block_b)))
        parts.append(block_b)
    return b"".join(parts)


def deserialize_css_table(data: bytes) -> dict:
    assert data[:4] == CSS_MAGIC
    count = struct.unpack_from("<H", data, 4)[0]
    offset = 6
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

def build_zstd_compressors(dict_path: Path = None):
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

    return compressors


def find_dict() -> Path:
    search = [
        PROJECT_ROOT / "data",
        PROJECT_ROOT / "data" / "zim",
    ]
    for d in search:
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


def measure_compression(articles_text: list, compressors: dict,
                        overhead_bytes: int = 0) -> dict:
    """Mede compressao para uma lista de textos."""
    total_raw = 0
    total_compressed = {lv: 0 for lv in compressors}

    for text in articles_text:
        raw = text.encode("utf-8")
        total_raw += len(raw)
        for lv, cctx in compressors.items():
            total_compressed[lv] += len(cctx.compress(raw))

    results = {}
    for lv in compressors:
        compressed = total_compressed[lv]
        total = compressed + overhead_bytes
        results[lv] = {
            "raw": total_raw,
            "compressed": compressed,
            "overhead": overhead_bytes,
            "total": total,
            "ratio": compressed / max(total_raw, 1) * 100,
            "ratio_oh": total / max(total_raw, 1) * 100,
        }
    return results


# =========================================================================
#  MAIN
# =========================================================================

def main():
    parser = argparse.ArgumentParser(
        description="PoC Fase 2: Template Extraction + CSS Patterns"
    )
    parser.add_argument("--zim", required=True)
    parser.add_argument("--sample", type=int, default=500)
    parser.add_argument("--min-articles", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    print("=" * 70)
    print("  PoC FASE 2: TEMPLATE EXTRACTION + CSS PATTERNS")
    print("=" * 70)
    print()

    # ---- EXTRAIR ----
    print("FASE 1: Extraindo artigos...")
    articles = extract_articles(args.zim, args.sample, args.seed)
    if not articles:
        print("ERRO: Nenhum artigo.")
        sys.exit(1)
    print()

    originals = [a["html"] for a in articles]
    n = len(originals)

    # ---- DESCOBRIR TEMPLATE ----
    print("FASE 2: Descobrindo template (prefixo + sufixo)...")
    t0 = time.perf_counter()
    template = discover_template(articles)
    t_disc = time.perf_counter() - t0

    print(f"   Tempo: {t_disc:.1f}s")
    print()
    print(f"   PREFIXO:")
    print(f"      Linhas comuns     : {template['prefix_line_count']}")
    print(f"      Bytes             : {template['prefix_bytes']}")
    print(f"      Match rate        : {template['prefix_match_rate'] * 100:.1f}%")
    print()
    print(f"   SUFIXO:")
    print(f"      Linhas comuns     : {template['suffix_line_count']}")
    print(f"      Bytes             : {template['suffix_bytes']}")
    print(f"      Match rate        : {template['suffix_match_rate'] * 100:.1f}%")
    print()

    # Analise de conteudo entre prefixo e sufixo
    boundary = find_template_boundary(template, articles)
    print(f"   CONTEUDO ENTRE PREFIXO E SUFIXO:")
    print(f"      Artigos que matcham ambos : {boundary['match_both']}/{n}")
    print(f"      So prefixo                : {boundary['match_prefix_only']}")
    print(f"      So sufixo                 : {boundary['match_suffix_only']}")
    print(f"      Nenhum                    : {boundary['match_neither']}")
    if boundary['content_sizes']:
        print(f"      Conteudo medio            : {boundary['content_avg'] / 1024:.1f} KB")
        print(f"      Conteudo min              : {boundary['content_min'] / 1024:.1f} KB")
        print(f"      Conteudo max              : {boundary['content_max'] / 1024:.1f} KB")
        print(f"      Template total            : {boundary['template_total'] / 1024:.1f} KB")
    print()

    # ---- PREVIEW DO TEMPLATE ----
    print("-" * 70)
    print("  PREVIEW: PREFIXO (primeiras 5 linhas)")
    print("-" * 70)
    for line in template["prefix_lines"][:5]:
        print(f"    {line.rstrip()}")
    print("    ...")
    print()
    print("  PREVIEW: SUFIXO (ultimas 5 linhas)")
    print("-" * 70)
    for line in template["suffix_lines"][-5:]:
        print(f"    {line.rstrip()}")
    print("    ...")
    print()

    # ---- DESCOBRIR CSS PATTERNS (FASE 1) ----
    print("FASE 3: Descobrindo CSS patterns (Fase 1)...")
    t0 = time.perf_counter()
    css_patterns = discover_css_patterns(articles, min_articles=args.min_articles)
    t_css = time.perf_counter() - t0
    print(f"   Tempo: {t_css:.1f}s")
    print(f"   Padroes CSS encontrados: {len(css_patterns)}")
    print()

    # ---- ANALISE DE REDUNDANCIA POR FASE ----
    print("=" * 70)
    print("  ANALISE: REDUNDANCIA POR FASE")
    print("=" * 70)
    print()

    total_html_bytes = sum(len(html.encode("utf-8")) for html in originals)
    template_total_bytes = template["prefix_bytes"] + template["suffix_bytes"]

    # Fase 2: quanto do HTML total e template?
    template_in_articles = 0
    for html in originals:
        if html.startswith(template["prefix_text"]):
            template_in_articles += template["prefix_bytes"]
        if html.endswith(template["suffix_text"]):
            template_in_articles += template["suffix_bytes"]

    css_in_articles = sum(
        info["bytes_per_article"] * info["article_count"]
        for info in css_patterns.values()
    )

    print(f"  HTML total (500 artigos)        : {total_html_bytes / 1024 / 1024:.2f} MB")
    print(f"  Template (prefixo + sufixo)      : {template_total_bytes / 1024:.1f} KB/artigo")
    print(f"  Template nos 500 artigos         : {template_in_articles / 1024 / 1024:.2f} MB "
          f"({template_in_articles / total_html_bytes * 100:.1f}%)")
    print(f"  CSS patterns nos 500 artigos     : {css_in_articles / 1024 / 1024:.2f} MB "
          f"({css_in_articles / total_html_bytes * 100:.1f}%)")
    print()

    # ---- ENCODE: 4 CENARIOS ----
    print("FASE 4: Encode (4 cenarios)...")
    print()

    t0 = time.perf_counter()

    # Cenario A: Original (sem nada)
    encoded_originals = originals

    # Cenario B: So Fase 1 (CSS)
    encoded_f1 = [encode_full(html, template, css_patterns, phase=1)
                  for html in originals]

    # Cenario C: So Fase 2 (Template)
    encoded_f2 = [encode_full(html, template, css_patterns, phase=2)
                  for html in originals]

    # Cenario D: Fase 1 + Fase 2
    encoded_f12 = [encode_full(html, template, css_patterns, phase=3)
                   for html in originals]

    t_enc = time.perf_counter() - t0
    print(f"   Encode completo: {t_enc:.1f}s")

    # Medir tamanhos
    def total_bytes(texts):
        return sum(len(t.encode("utf-8")) for t in texts)

    sizes = {
        "Original": total_bytes(encoded_originals),
        "Fase1_CSS": total_bytes(encoded_f1),
        "Fase2_Template": total_bytes(encoded_f2),
        "Fase1+2": total_bytes(encoded_f12),
    }

    print()
    for nome, sz in sizes.items():
        pct = sz / max(total_bytes(originals), 1) * 100
        diff = total_bytes(originals) - sz
        print(f"   {nome:<20} {sz / 1024 / 1024:.2f} MB  "
              f"({pct:.1f}% do original, -{diff / 1024:.0f} KB)")
    print()

    # ---- ROUND-TRIP VALIDATION ----
    print("FASE 5: Validando round-trip (todos os cenarios)...")
    t0 = time.perf_counter()

    css_table = {pid: info["full_block"] for pid, info in css_patterns.items()}
    scenarios_validate = [
        ("Fase1_CSS", encoded_f1, 1),
        ("Fase2_Template", encoded_f2, 2),
        ("Fase1+2", encoded_f12, 3),
    ]

    all_ok = True
    for nome, encoded_list, phase in scenarios_validate:
        ok = 0
        fail = 0
        fail_example = None
        for i, (original, encoded) in enumerate(zip(originals, encoded_list)):
            decoded = decode_full(encoded, template, css_table, phase=phase)
            if decoded == original:
                ok += 1
            else:
                fail += 1
                if fail_example is None:
                    # Debug
                    min_len = min(len(original), len(decoded))
                    pos = None
                    for j in range(min_len):
                        if original[j] != decoded[j]:
                            pos = j
                            break
                    if pos is None:
                        pos = min_len
                    ctx_o = repr(original[max(0, pos - 30):pos + 30])
                    ctx_d = repr(decoded[max(0, pos - 30):pos + 30])
                    fail_example = (
                        f"Artigo {i} ('{articles[i]['title']}'): "
                        f"pos {pos}, len orig={len(original)} dec={len(decoded)}\n"
                        f"      orig: {ctx_o}\n"
                        f"      dec : {ctx_d}"
                    )

        status = "OK" if fail == 0 else "FALHA"
        print(f"   {nome:<20} {ok}/{len(originals)} {status}")

        if fail > 0:
            all_ok = False
            print(f"      Exemplo: {fail_example}")

    rt_time = time.perf_counter() - t0
    print(f"   Tempo: {rt_time:.1f}s")

    if not all_ok:
        print()
        print("   >>> CORRIGIR ANTES DE PROSSEGUIR.")
        sys.exit(1)
    else:
        print()
        print("   >>> TODOS OS CENARIOS: ROUND-TRIP 100% VALIDADO.")
    print()

    # ---- COMPRESSAO ----
    print("FASE 6: Compressao comparativa...")

    dict_path = find_dict()
    if dict_path:
        print(f"   Dicionario Zstd: {dict_path.name}")
    else:
        print("   Dicionario Zstd: NENHUM")

    compressors = build_zstd_compressors(dict_path)

    # Overhead: template serializado + CSS table serializada
    template_bytes = serialize_template(template)
    css_bytes = serialize_css_table(css_patterns)
    print(f"   Template serializado : {len(template_bytes)} bytes")
    print(f"   CSS table serializada: {len(css_bytes)} bytes")
    print()

    # Medir compressao para cada cenario e nivel
    cenarios_comp = {
        "Original": {
            "articles": encoded_originals,
            "overhead": 0,
        },
        "Fase1 (CSS)": {
            "articles": encoded_f1,
            "overhead": len(css_bytes),
        },
        "Fase2 (Template)": {
            "articles": encoded_f2,
            "overhead": len(template_bytes),
        },
        "Fase1+2 (ambos)": {
            "articles": encoded_f12,
            "overhead": len(template_bytes) + len(css_bytes),
        },
    }

    # Tabela de resultados
    print("-" * 82)
    print(f"  {'CENARIO':<22} {'Zstd-9':<12} {'%':<7} {'Zstd-19':<12} {'%':<7} {'+OH-19':<12}")
    print("-" * 82)

    all_results = {}
    for nome, cfg in cenarios_comp.items():
        m9 = measure_compression(
            cfg["articles"], {9: compressors[9]}, cfg["overhead"]
        )[9]
        m19 = measure_compression(
            cfg["articles"], {19: compressors[19]}, cfg["overhead"]
        )[19]

        all_results[nome] = {"9": m9, "19": m19}

        print(
            f"  {nome:<22} "
            f"{m9['total'] / 1024 / 1024:<12.2f} "
            f"{m9['ratio_oh']:<7.1f} "
            f"{m19['compressed'] / 1024 / 1024:<12.2f} "
            f"{m19['ratio']:<7.1f} "
            f"{m19['total'] / 1024 / 1024:<12.2f}"
        )

    print("-" * 82)
    print()

    # ---- GANHO REAL ACUMULADO ----
    print("=" * 70)
    print("  GANHO REAL ACUMULADO (vs Original Zstd-9)")
    print("=" * 70)
    print()

    baseline = all_results["Original"]["9"]["total"]

    ganhos = [
        ("Original Zstd-9 (baseline)", baseline),
        ("+ Subir Zstd-19", all_results["Original"]["19"]["total"]),
        ("+ Fase1 CSS pattern", all_results["Fase1 (CSS)"]["9"]["total"]),
        ("+ Fase2 Template", all_results["Fase2 (Template)"]["9"]["total"]),
        ("+ Fase1+2 ambos", all_results["Fase1+2 (ambos)"]["9"]["total"]),
        ("+ Fase1+2 + Zstd-19", all_results["Fase1+2 (ambos)"]["19"]["total"]),
    ]

    for label, val in ganhos:
        saving = baseline - val
        pct = saving / max(baseline, 1) * 100
        bar = "#" * max(1, int(pct / 2))
        print(f"  {label:<30} {val / 1024 / 1024:.2f} MB  "
              f"({pct:+.1f}%) {bar}")

    print()

    # ---- EXTRAPOLACAO ----
    est_total = 12754
    scale = est_total / max(n, 1)

    best = all_results["Fase1+2 (ambos)"]["19"]["total"]
    best_saving = baseline - best
    best_pct = best_saving / max(baseline, 1) * 100

    print(f"  EXTRAPOLACAO ({est_total} artigos):")
    print(f"    Original Zstd-9 : ~{baseline * scale / 1024 / 1024:.1f} MB")
    print(f"    Fase1+2+Zstd-19 : ~{best * scale / 1024 / 1024:.1f} MB")
    print(f"    Economia total  : ~{best_saving * scale / 1024 / 1024:.1f} MB "
          f"({best_pct:.1f}%)")
    print()

    # ---- BREAKDOWN: QUANTO CADA FASE CONTRIBUI ----
    print("-" * 70)
    print("  BREAKDOWN: CONTRIBUICAO DE CADA FASE")
    print("-" * 70)
    print()

    base = all_results["Original"]["9"]["total"]
    f1_only = all_results["Fase1 (CSS)"]["9"]["total"]
    f2_only = all_results["Fase2 (Template)"]["9"]["total"]
    f12 = all_results["Fase1+2 (ambos)"]["9"]["total"]
    f12_19 = all_results["Fase1+2 (ambos)"]["19"]["total"]

    f1_gain = base - f1_only
    f2_gain = base - f2_only
    synergy = (f1_gain + f2_gain) - (base - f12)
    level_gain = f12 - f12_19

    print(f"  Fase 1 (CSS) isolada      : -{f1_gain / 1024:.0f} KB")
    print(f"  Fase 2 (Template) isolada : -{f2_gain / 1024:.0f} KB")
    print(f"  Soma isolada              : -{(f1_gain + f2_gain) / 1024:.0f} KB")
    print(f"  Fase 1+2 combinado        : -{(base - f12) / 1024:.0f} KB")
    print(f"  Sinergia (combinado - soma): {synergy / 1024:+.0f} KB")
    print(f"  + Zstd-19 (nivel extra)   : -{level_gain / 1024:.0f} KB adicional")
    print(f"  TOTAL (Fase1+2 + Zstd-19) : -{best_saving / 1024:.0f} KB")
    print()

    # ---- VEREDICTO ----
    if best_pct > 20:
        v = "EXCELENTE. Template + CSS + Zstd alto = ganho massivo."
    elif best_pct > 10:
        v = "OTIMO. Pipeline completo entrega ganho significativo."
    elif best_pct > 5:
        v = "BOM. Ganho consistente, justifica implementacao."
    else:
        v = "MODERADO. Avaliar se a complexidade compensa."

    print(f"  >>> {v}")
    print()


if __name__ == "__main__":
    main()