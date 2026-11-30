# experiments/poc_template_v3.py
"""
PoC Fase 3 — Multi-Region Template Extraction + CSS Patterns
=============================================================
Fix vs Fase 2:
  - Alinhamento a <html>...</html> (resolve lixo binario no inicio)
  - Descoberta multi-regiao (LCP antes do titulo + LCP depois do titulo + LCS)
  - Comparacao caractere-a-caractere (nao linha-a-linha)
  - Codec lossless com round-trip validado

Uso:
    python experiments/poc_template_v3.py --zim data/zim/wikipedia_pt_computer_maxi_2026-01.zim --sample 500
"""
import re
import sys
import time
import hashlib
import struct
import argparse
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import zstandard as zstd


# ============================================================
#  HELPERS
# ============================================================

def longest_common_prefix(strs):
    """LCP caractere-a-caractere."""
    if not strs:
        return ""
    p = strs[0]
    for s in strs[1:]:
        ml = min(len(p), len(s))
        i = 0
        while i < ml and p[i] == s[i]:
            i += 1
        p = p[:i]
        if not p:
            break
    return p


def longest_common_suffix(strs):
    """LCS caractere-a-caractere."""
    if not strs:
        return ""
    s0 = strs[0]
    for s in strs[1:]:
        ml = min(len(s0), len(s))
        i = 1
        while i <= ml and s0[-i] == s[-i]:
            i += 1
        s0 = s0[-(i - 1):] if i > 1 else ""
        if not s0:
            break
    return s0


# ============================================================
#  EXTRACTION
# ============================================================

def extract_articles(zim_path, sample, seed):
    import random
    rng = random.Random(seed)
    print(f"   Extraindo de {Path(zim_path).name}...")
    try:
        from src.houses.thoth_engine.extractor import ZIMExtractor
    except ImportError as e:
        print(f"   ERRO: {e}")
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
            all_articles.append({"title": art.get("title", "?"), "html": html})
        if count % 500 == 0:
            print(f"      Escaneados: {count}, validos: {len(all_articles)}")
        if len(all_articles) >= sample * 3:
            break

    selected = rng.sample(all_articles, min(sample, len(all_articles)))
    print(f"   Artigos: {len(selected)}")
    return selected


# ============================================================
#  ALIGNMENT
# ============================================================

def align_article(html):
    """Alinha a <html>...</html>. Retorna (pre_junk, aligned, post_junk)."""
    start = html.find("<html")
    if start < 0:
        start = html.find("<!DOCTYPE")
    if start < 0:
        start = 0
    end = html.rfind("</html>")
    if end >= 0:
        end += len("</html>")
    else:
        end = len(html)
    return html[:start], html[start:end], html[end:]


# ============================================================
#  MULTI-REGION TEMPLATE DISCOVERY
# ============================================================

def discover_template(aligned_texts):
    """
    Descobre template multi-regiao.

    Estrutura do HTML alinhado:
        [REGIAO_A] <title> TITULO </title> [REGIAO_B] ...CONTEUDO... [REGIAO_C]

    REGIAO_A = LCP (prefixo comum, inclui tag <title>)
    TITULO = titulo do artigo (varia)
    REGIAO_B = LCP do texto apos </title> (head boilerplate, body wrappers)
    REGIAO_C = LCS (sufixo comum, closing tags + </html>)
    """
    # Regiao A: LCP de todos os textos alinhados
    region_a = longest_common_prefix(aligned_texts)

    # Extrair titulo e resto para cada artigo
    title_contents = []
    rest_after_title = []

    for txt in aligned_texts:
        close_pos = txt.find("</title>", len(region_a))
        if close_pos >= 0:
            title_contents.append(txt[len(region_a):close_pos])
            rest_after_title.append(txt[close_pos + len("</title>"):])
        else:
            title_contents.append(txt[len(region_a):])
            rest_after_title.append("")

    # Regiao B: LCP do rest_after_title
    region_b = longest_common_prefix(rest_after_title)

    # Regiao C: LCS do rest_after_title
    region_c = longest_common_suffix(rest_after_title)

    # Garantir sem sobreposicao entre B e C
    if rest_after_title:
        min_rest = min(len(r) for r in rest_after_title)
        overlap = len(region_b) + len(region_c) - min_rest
        if overlap > 0:
            region_c = region_c[overlap:]

    return {
        "region_a": region_a,
        "region_b": region_b,
        "region_c": region_c,
        "title_contents": title_contents,
        "rest_after_title": rest_after_title,
    }


# ============================================================
#  CODEC
# ============================================================

def encode_article(aligned_text, template):
    """Encode de um artigo alinhado."""
    ra = template["region_a"]
    rb = template["region_b"]
    rc = template["region_c"]

    close_pos = aligned_text.find("</title>", len(ra))
    has_close = close_pos >= 0

    if has_close:
        title = aligned_text[len(ra):close_pos]
        rest = aligned_text[close_pos + len("</title>"):]
    else:
        title = aligned_text[len(ra):]
        rest = ""

    after_b = rest[len(rb):] if rest.startswith(rb) else rest
    middle = after_b[:-len(rc)] if rc and after_b.endswith(rc) else after_b

    return {"title": title, "middle": middle, "has_close": has_close}


def decode_article(encoded, template):
    """Decode de um artigo."""
    result = template["region_a"] + encoded["title"]
    if encoded.get("has_close", True):
        result += "</title>"
    result += template["region_b"] + encoded["middle"] + template["region_c"]
    return result


def encode_full(aligned_data, template):
    """Encode com pre/post junk."""
    enc = encode_article(aligned_data[1], template)
    return {
        "pre_junk": aligned_data[0],
        "post_junk": aligned_data[2],
        **enc,
    }


def decode_full(encoded, template):
    """Decode com pre/post junk."""
    aligned = decode_article(encoded, template)
    return encoded["pre_junk"] + aligned + encoded["post_junk"]


def serialized_size(enc):
    """Tamanho serializado de um artigo codificado."""
    total = 1  # flag byte
    for key in ["pre_junk", "title", "middle", "post_junk"]:
        total += 4 + len(enc[key].encode("utf-8"))
    return total


def serialize_encoded(enc):
    """Serializa artigo codificado para bytes."""
    parts = [struct.pack("<B", 1 if enc.get("has_close", True) else 0)]
    for key in ["pre_junk", "title", "middle", "post_junk"]:
        val = enc[key].encode("utf-8")
        parts.append(struct.pack("<I", len(val)))
        parts.append(val)
    return b"".join(parts)


# ============================================================
#  CSS PATTERNS (FASE 1)
# ============================================================

STYLE_BLOCK_RE = re.compile(r'<style[^>]*>(.*?)</style>', re.DOTALL)
PMARK_RE = re.compile(r'<!-- PMX:(\d+) -->')
PMARK_FMT = "<!-- PMX:{pid} -->"


def discover_css_patterns(articles, min_articles=10):
    hash_to_info = {}
    for i, art in enumerate(articles):
        seen = set()
        for m in STYLE_BLOCK_RE.finditer(art["html"]):
            full = m.group(0)
            inner = m.group(1)
            if len(inner.strip()) <= 50:
                continue
            inner_norm = re.sub(r'\s+', ' ', inner).strip()
            h = hashlib.sha256(inner_norm.encode("utf-8")).hexdigest()[:16]
            if h in seen:
                continue
            seen.add(h)
            if h not in hash_to_info:
                hash_to_info[h] = {
                    "full_block": full,
                    "inner_normalized": inner_norm,
                    "articles": set(),
                    "bytes_per_article": len(full.encode("utf-8")),
                }
            hash_to_info[h]["articles"].add(i)

    patterns = {}
    pid = 0
    for h, info in hash_to_info.items():
        if len(info["articles"]) >= min_articles:
            patterns[pid] = info
            pid += 1
    return patterns


def apply_css_encode(text, css_patterns):
    result = text
    for pid, info in css_patterns.items():
        target = info["inner_normalized"]
        marker = PMARK_FMT.format(pid=pid)

        def make_replacer(tn, mk):
            def replacer(m):
                if re.sub(r'\s+', ' ', m.group(1).strip()).strip() == tn:
                    return mk
                return m.group(0)
            return replacer

        result = STYLE_BLOCK_RE.sub(make_replacer(target, marker), result)
    return result


def apply_css_decode(text, css_table):
    def expand(m):
        return css_table.get(int(m.group(1)), m.group(0))
    return PMARK_RE.sub(expand, text)


# ============================================================
#  SERIALIZACAO DE TABELAS
# ============================================================

def serialize_template(template):
    parts = [b"TPL2"]
    for key in ["region_a", "region_b", "region_c"]:
        val = template[key].encode("utf-8")
        parts.append(struct.pack("<I", len(val)))
        parts.append(val)
    return b"".join(parts)


def serialize_css_table(css_patterns):
    parts = [b"PMX1", struct.pack("<H", len(css_patterns))]
    for pid, info in sorted(css_patterns.items()):
        block_b = info["full_block"].encode("utf-8")
        parts.append(struct.pack("<H", pid))
        parts.append(struct.pack("<I", len(block_b)))
        parts.append(block_b)
    return b"".join(parts)


# ============================================================
#  COMPRESSAO
# ============================================================

def find_dict():
    for d in [PROJECT_ROOT / "data"]:
        for name in ["thoth_dictionary.zdict", "thoth_zstd_v8.zdict"]:
            p = d / name
            if p.exists():
                return p
        dicts = list(d.glob("*.zdict"))
        if dicts:
            return dicts[0]
    return None


def build_compressors(dict_path=None):
    dict_obj = None
    if dict_path and dict_path.exists():
        with open(dict_path, "rb") as f:
            dict_obj = zstd.ZstdCompressionDict(f.read())
    result = {}
    for level in [9, 19]:
        kw = {"level": level}
        if dict_obj:
            kw["dict_data"] = dict_obj
        result[level] = zstd.ZstdCompressor(**kw)
    return result


# ============================================================
#  MAIN
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="PoC Fase 3: Multi-Region Template")
    parser.add_argument("--zim", required=True)
    parser.add_argument("--sample", type=int, default=500)
    parser.add_argument("--min-articles", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    print("=" * 70)
    print("  PoC FASE 3: MULTI-REGION TEMPLATE EXTRACTION + CSS PATTERNS")
    print("=" * 70)
    print()

    # ---- EXTRAIR ----
    print("FASE 1: Extraindo artigos...")
    articles = extract_articles(args.zim, args.sample, args.seed)
    if not articles:
        print("ERRO: Nenhum artigo.")
        sys.exit(1)
    originals = [a["html"] for a in articles]
    n = len(originals)
    print()

    # ---- ALINHAR ----
    print("FASE 2: Alinhando a <html>...</html>...")
    t0 = time.perf_counter()
    aligned_data = [align_article(html) for html in originals]
    aligned_texts = [d[1] for d in aligned_data]

    pre_sizes = [len(d[0]) for d in aligned_data]
    ali_sizes = [len(d[1].encode("utf-8")) for d in aligned_data]
    post_sizes = [len(d[2]) for d in aligned_data]

    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")
    print(f"   Alinhados: {n}")
    has_pre = sum(1 for s in pre_sizes if s > 0)
    print(f"   Com pre-junk: {has_pre}/{n} (max: {max(pre_sizes)} bytes)")
    print(f"   Alinhado medio: {sum(ali_sizes) / n / 1024:.1f} KB")
    print()

    # ---- DESCOBRIR TEMPLATE ----
    print("FASE 3: Descobrindo template multi-regiao...")
    t0 = time.perf_counter()
    template = discover_template(aligned_texts)
    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")
    print()

    ra = template["region_a"]
    rb = template["region_b"]
    rc = template["region_c"]

    # ---- REPORT ----
    print("-" * 70)
    print("  REGIOES DO TEMPLATE")
    print("-" * 70)
    print()

    def report(name, text, max_ctx=80):
        nb = len(text.encode("utf-8"))
        print(f"  {name}")
        print(f"    Bytes: {nb}")
        if text:
            # Contexto: fim do texto (onde comeca o que varia)
            end_ctx = text[-max_ctx:].replace("\n", "\\n")
            if len(text) > max_ctx:
                end_ctx = "..." + end_ctx
            print(f"    Fim  : {end_ctx}")
        print()

    report("REGIAO A — Prefixo comum (antes do titulo):", ra)
    report("REGIAO B — Pos-</title> comum (head+body boilerplate):", rb)
    report("REGIAO C — Sufixo comum (closing tags):", rc)

    tmpl_bytes = len(ra.encode("utf-8")) + len(rb.encode("utf-8")) + len(rc.encode("utf-8"))
    avg_html = sum(ali_sizes) / n
    print(f"  RESUMO:")
    print(f"    Template total      : {tmpl_bytes / 1024:.1f} KB (1x)")
    print(f"    Media por artigo    : {avg_html / 1024:.1f} KB")
    print(f"    % template do HTML  : {tmpl_bytes / avg_html * 100:.1f}%")
    print(f"    Economia 500 art.   : ~{tmpl_bytes * n / 1024 / 1024:.1f} MB (pre-Zstd)")
    print()

    # Titulos encontrados
    titles = template["title_contents"]
    unique_titles = len(set(titles))
    avg_title = sum(len(t.encode("utf-8")) for t in titles) / n
    print(f"    Titulos unicos      : {unique_titles}/{n}")
    print(f"    Titulo medio        : {avg_title:.0f} bytes")
    print()

    # ---- ENCODE ----
    print("FASE 4: Encode...")
    t0 = time.perf_counter()

    encoded_articles = [encode_full(ad, template) for ad in aligned_data]

    # CSS patterns
    css_patterns = discover_css_patterns(articles, args.min_articles)
    css_table = {pid: info["full_block"] for pid, info in css_patterns.items()}
    print(f"   CSS patterns: {len(css_patterns)}")

    # Tamanhos
    orig_total = sum(len(html.encode("utf-8")) for html in originals)
    enc_sizes = [serialized_size(e) for e in encoded_articles]
    enc_total = sum(enc_sizes)

    # Combined (template + CSS no middle)
    combined_articles = []
    for enc in encoded_articles:
        mid_css = apply_css_encode(enc["middle"], css_patterns)
        combined_articles.append({**enc, "middle": mid_css})
    comb_sizes = [serialized_size(e) for e in combined_articles]
    comb_total = sum(comb_sizes)

    print(f"   Encode: {time.perf_counter() - t0:.1f}s")
    print(f"   Original          : {orig_total / 1024 / 1024:.2f} MB")
    print(f"   Template-encoded  : {enc_total / 1024 / 1024:.2f} MB "
          f"(-{(orig_total - enc_total) / 1024:.0f} KB, "
          f"{(1 - enc_total / orig_total) * 100:.1f}%)")
    print(f"   Template+CSS-enc  : {comb_total / 1024 / 1024:.2f} MB "
          f"(-{(orig_total - comb_total) / 1024:.0f} KB, "
          f"{(1 - comb_total / orig_total) * 100:.1f}%)")
    print()

    # ---- ROUND-TRIP ----
    print("FASE 5: Round-trip validation...")
    t0 = time.perf_counter()

    # Template only
    rt_ok = 0
    rt_fail = 0
    rt_example = None
    for i in range(n):
        decoded = decode_full(encoded_articles[i], template)
        if decoded == originals[i]:
            rt_ok += 1
        else:
            rt_fail += 1
            if rt_example is None:
                ml = min(len(originals[i]), len(decoded))
                pos = next((j for j in range(ml) if originals[i][j] != decoded[j]), ml)
                ctx_o = repr(originals[i][max(0, pos - 30):pos + 30])
                ctx_d = repr(decoded[max(0, pos - 30):pos + 30])
                rt_example = (f"Artigo {i}: pos {pos}\n"
                              f"      orig: {ctx_o}\n      dec : {ctx_d}")

    print(f"   Template codec: {rt_ok}/{n} OK", end="")
    if rt_fail > 0:
        print(f" | {rt_fail} FALHA")
        print(f"      {rt_example}")
        sys.exit(1)
    print()

    # Template + CSS
    rt2_ok = 0
    rt2_fail = 0
    for i in range(n):
        html_restored = decode_full(combined_articles[i], template)
        html_final = apply_css_decode(html_restored, css_table)
        if html_final == originals[i]:
            rt2_ok += 1
        else:
            rt2_fail += 1

    print(f"   Template+CSS  : {rt2_ok}/{n} OK", end="")
    if rt2_fail > 0:
        print(f" | {rt2_fail} FALHA")
        sys.exit(1)
    print()

    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")
    print("   >>> TODOS OS CODECS LOSSLESS VALIDADOS.")
    print()

    # ---- COMPRESSAO ----
    print("FASE 6: Compressao comparativa...")

    dict_path = find_dict()
    if dict_path:
        print(f"   Dicionario: {dict_path.name}")
    compressors = build_compressors(dict_path)

    tmpl_serial = serialize_template(template)
    css_serial = serialize_css_table(css_patterns) if css_patterns else b""
    print(f"   Template table : {len(tmpl_serial)} bytes")
    print(f"   CSS table      : {len(css_serial)} bytes")
    print()

    # Preparar dados para compressao
    # Original: comprimir cada HTML individualmente
    orig_bytes = [html.encode("utf-8") for html in originals]
    # Template: serializar cada artigo codificado
    tmpl_enc_bytes = [serialize_encoded(e) for e in encoded_articles]
    # CSS: codificar CSS no HTML original
    css_enc_bytes = [apply_css_encode(html, css_patterns).encode("utf-8")
                     for html in originals]
    # Combined: serializar artigos combinados
    comb_enc_bytes = [serialize_encoded(e) for e in combined_articles]

    scenarios = [
        ("Original", orig_bytes, 0),
        ("Fase1 CSS", css_enc_bytes, len(css_serial)),
        ("Fase2 Template", tmpl_enc_bytes, len(tmpl_serial)),
        ("Fase1+2", comb_enc_bytes, len(tmpl_serial) + len(css_serial)),
    ]

    results = {}
    for nome, data, overhead in scenarios:
        for level in [9, 19]:
            cctx = compressors[level]
            total_raw = 0
            total_comp = 0
            for raw in data:
                total_raw += len(raw)
                total_comp += len(cctx.compress(raw))
            results[(nome, level)] = {
                "raw": total_raw,
                "comp": total_comp,
                "oh": overhead,
                "total": total_comp + overhead,
                "ratio": total_comp / max(total_raw, 1) * 100,
            }

    # Tabela
    print("-" * 78)
    print(f"  {'CENARIO':<20} {'Zstd-9':<10} {'%':<7} {'+OH-9':<10} "
          f"{'Zstd-19':<10} {'+OH-19':<10}")
    print("-" * 78)

    for nome, _, _ in scenarios:
        r9 = results[(nome, 9)]
        r19 = results[(nome, 19)]
        print(
            f"  {nome:<20} "
            f"{r9['comp'] / 1024 / 1024:<10.2f} "
            f"{r9['ratio']:<7.1f} "
            f"{r9['total'] / 1024 / 1024:<10.2f} "
            f"{r19['comp'] / 1024 / 1024:<10.2f} "
            f"{r19['total'] / 1024 / 1024:<10.2f}"
        )
    print("-" * 78)
    print()

    # ---- GANHO REAL ----
    print("=" * 70)
    print("  GANHO REAL (vs Original Zstd-9)")
    print("=" * 70)
    print()

    baseline = results[("Original", 9)]["total"]

    comparisons = [
        ("Original Zstd-9 (baseline)", "Original", 9),
        ("Original Zstd-19", "Original", 19),
        ("Fase1 CSS + Zstd-9", "Fase1 CSS", 9),
        ("Fase2 Template + Zstd-9", "Fase2 Template", 9),
        ("Fase1+2 + Zstd-9", "Fase1+2", 9),
        ("Fase1+2 + Zstd-19", "Fase1+2", 19),
    ]

    for label, nome, level in comparisons:
        val = results[(nome, level)]["total"]
        saving = baseline - val
        pct = saving / max(baseline, 1) * 100
        bar = "#" * max(0, int(pct / 2))
        print(f"  {label:<30} {val / 1024 / 1024:.2f} MB  ({pct:+.1f}%) {bar}")

    print()

    # Melhor cenario
    best_key = min(results, key=lambda k: results[k]["total"])
    best = results[best_key]
    best_saving = baseline - best["total"]
    best_pct = best_saving / max(baseline, 1) * 100

    # Extrapolacao
    est_total = 12754
    scale = est_total / max(n, 1)

    print(f"  MELHOR: {best_key[0]} + Zstd-{best_key[1]}")
    print(f"    Economia (500 art.)  : {best_saving / 1024:.0f} KB ({best_pct:.1f}%)")
    print(f"    Extrapolacao ({est_total} art.):")
    print(f"      Original Zstd-9  : ~{baseline * scale / 1024 / 1024:.1f} MB")
    print(f"      Melhor cenario   : ~{best['total'] * scale / 1024 / 1024:.1f} MB")
    print(f"      Economia total   : ~{best_saving * scale / 1024 / 1024:.1f} MB")
    print()

    # ---- BREAKDOWN ----
    print("-" * 70)
    print("  BREAKDOWN: CONTRIBUICAO DE CADA FASE")
    print("-" * 70)
    print()

    f1 = baseline - results[("Fase1 CSS", 9)]["total"]
    f2 = baseline - results[("Fase2 Template", 9)]["total"]
    f12 = baseline - results[("Fase1+2", 9)]["total"]
    synergy = f12 - (f1 + f2)

    print(f"  Fase 1 (CSS) isolada       : -{f1 / 1024:.0f} KB")
    print(f"  Fase 2 (Template) isolada  : -{f2 / 1024:.0f} KB")
    print(f"  Fase 1+2 combinado         : -{f12 / 1024:.0f} KB")
    print(f"  Sinergia (comb - soma)     : {synergy / 1024:+.0f} KB")
    if synergy < -10:
        print(f"    (negativo = sobreposicao: CSS e Template capturam mesmos bytes)")
    print()

    # ---- VEREDICTO ----
    if best_pct > 30:
        v = "EXCELENTE. Template extraction e transformador."
    elif best_pct > 20:
        v = "OTIMO. Template + CSS = ganho massivo."
    elif best_pct > 10:
        v = "BOM. Pipeline completo entrega ganho significativo."
    else:
        v = "MODERADO. Considerar abordagens adicionais."

    print(f"  >>> {v}")
    print()


if __name__ == "__main__":
    main()