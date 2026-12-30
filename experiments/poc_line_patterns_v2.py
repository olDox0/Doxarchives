# experiments/poc_line_patterns_v2.py
"""
PoC Fase 4 v2 — Line-Level Pattern Replacement (CORRIGIDO + MULTI-LINE)
========================================================================
Correcoes:
  - Indentacao: decode preserva indentacao original de cada artigo
  - Multi-line: linhas consecutivas comuns viram um unico padrao

Uso:
    python experiments/poc_line_patterns_v2.py --zim data/zim/wikipedia_pt_computer_maxi_2026-01.zim --sample 500
"""
import re
import sys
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


# ============================================================
#  HELPERS
# ============================================================

def longest_common_prefix(strs):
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
#  TEMPLATE (FASE 2)
# ============================================================

def discover_template(aligned_texts):
    region_a = longest_common_prefix(aligned_texts)
    rest_after_title = []
    for txt in aligned_texts:
        close_pos = txt.find("</title>", len(region_a))
        if close_pos >= 0:
            rest_after_title.append(txt[close_pos + len("</title>"):])
        else:
            rest_after_title.append(txt[len(region_a):])
    region_b = longest_common_prefix(rest_after_title)
    region_c = longest_common_suffix(rest_after_title)
    if rest_after_title:
        min_rest = min(len(r) for r in rest_after_title)
        overlap = len(region_b) + len(region_c) - min_rest
        if overlap > 0:
            region_c = region_c[overlap:]
    return {
        "region_a": region_a,
        "region_b": region_b,
        "region_c": region_c,
    }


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
        count = len(info["articles"])
        if count >= min_articles:
            patterns[pid] = {**info, "article_count": count}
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
#  MULTI-LINE PATTERN DISCOVERY (FASE 4 v2)
# ============================================================

def discover_multiline_patterns(aligned_texts, min_pct=0.90, min_block_bytes=20):
    """
    Descobre blocos multi-linha consecutivos que sao 100% identicos
    (em stripped form) entre >= min_pct dos artigos.

    Metodo:
      1. Para cada par (artigo, posicao), hash das proximas N linhas stripped
      2. Encontrar sequencias de linhas stripped que aparecem juntas
         em >= min_pct dos artigos
      3. Estender ao maximo (greedy)
      4. Deduplicar (nao sobrepor blocos ja encontrados)

    Retorna lista de padroes ordenados por economia:
        [{"stripped_lines": [str, ...], "article_count": int, "total_bytes": int}, ...]
    """
    n = len(aligned_texts)

    # Passo 1: Para cada artigo, splitar em linhas e stripped
    article_lines = []  # lista de lista de (original, stripped)
    for txt in aligned_texts:
        lines = txt.splitlines(keepends=True)
        pairs = []
        for line in lines:
            stripped = line.strip()
            pairs.append((line, stripped))
        article_lines.append(pairs)

    # Passo 2: Hash de janelas deslizantes
    # Para cada tamanho de janela (2 a 8), encontrar blocos comuns
    min_count = int(n * min_pct)
    found_patterns = []  # (tuple_of_stripped, count, total_bytes_original)
    covered = [set() for _ in range(n)]  # indices de linhas ja cobertas

    for win_size in range(8, 1, -1):  # Maior janela primeiro
        # Contar ocorrencias de cada janela de win_size linhas
        window_counter = Counter()  # tuple(stripped...) -> count
        window_articles = defaultdict(set)  # tuple -> set(artigo_idx)
        window_originals = {}  # tuple -> lista de linhas originais do primeiro artigo

        for art_idx, pairs in enumerate(article_lines):
            seen_in_article = set()
            for i in range(len(pairs) - win_size + 1):
                # Pular se alguma linha ja esta coberta
                if any((art_idx, i + k) in covered[art_idx] for k in range(win_size)):
                    continue

                key = tuple(pairs[i + k][1] for k in range(win_size))

                # Pular chaves com linhas muito curtas
                if any(len(s) < 5 for s in key):
                    continue

                if key in seen_in_article:
                    continue
                seen_in_article.add(key)

                window_counter[key] += 1
                window_articles[key].add(art_idx)
                if key not in window_originals:
                    window_originals[key] = [pairs[i + k][0] for k in range(win_size)]

        # Filtrar por frequencia minima
        for key, count in window_counter.items():
            if count < min_count:
                continue

            originals = window_originals[key]
            total_bytes = sum(len(o.encode("utf-8")) for o in originals) * count

            found_patterns.append({
                "stripped_lines": list(key),
                "original_lines": originals,
                "article_count": count,
                "article_set": window_articles[key],
                "win_size": win_size,
                "total_bytes": total_bytes,
            })

            # Marcar linhas cobertas (para evitar sobreposicao)
            for art_idx in window_articles[key]:
                pairs = article_lines[art_idx]
                for i in range(len(pairs) - win_size + 1):
                    test_key = tuple(pairs[i + k][1] for k in range(win_size))
                    if test_key == key:
                        for k in range(win_size):
                            covered[art_idx].add(i + k)

    # Passo 3: Ordenar por economia total
    found_patterns.sort(key=lambda p: p["total_bytes"], reverse=True)
    return found_patterns


# ============================================================
#  LINE PATTERN ENCODE/DECODE (CORRIGIDO)
# ============================================================

# Token format: «LX:XX» for single-line, «LB:XX» for block (multi-line)
SLMARK_RE = re.compile(r'«LX:([0-9a-f]{2})»')
#BLMARK_RE = re.compile(r'«LB:([0-9a-f]{2})»')
BLMARK_RE = re.compile(r'«LB:([0-9a-f]{2}):([\d,]+)»')


def apply_block_encode(text, patterns, max_patterns=256):
    """
    Substitui blocos multi-linha por tokens.
    
    CORRECAO: o token substitui o CONTEUDO da linha (stripped).
    A indentacao original de cada linha e preservada no texto ao redor.
    O token ocupa a posicao das linhas originais.
    """
    lines = text.splitlines(keepends=True)
    n_lines = len(lines)

    # Marcar quais linhas ja foram substituidas
    replaced = [False] * n_lines
    replacements = {}  # pos -> (token, n_lines_consumidas)

    for pid, pat in enumerate(patterns[:max_patterns]):
        win = len(pat["stripped_lines"])
        target = pat["stripped_lines"]
        token = f"«LB:{pid:02x}»"

        i = 0
        while i <= n_lines - win:
            if any(replaced[i + k] for k in range(win)):
                i += 1
                continue

            # Comparar stripped
            match = True
            for k in range(win):
                if lines[i + k].strip() != target[k]:
                    match = False
                    break

            if match:
                indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
                iwidths = ",".join(
                    str(len(lines[i+k]) - len(lines[i+k].lstrip()))
                    for k in range(win)
                )
                tok = f"«LB:{pid:02x}:{iwidths}»"
                replacements[i] = (indent + tok + "\n", win)
                for k in range(win):
                    replaced[i + k] = True
                i += win
            else:
                i += 1

    # Reconstruir
    result = []
    i = 0
    while i < n_lines:
        if i in replacements:
            token_line, skip = replacements[i]
            result.append(token_line)
            i += skip
        else:
            result.append(lines[i])
            i += 1

    return "".join(result)


def apply_block_decode(text, patterns):
    """
    Expande tokens para o conteudo original.
    Usa stripped_lines do dicionario + larguras de indentacao
    serializadas no proprio token. Lossless garantido.
    """
    lines = text.splitlines(keepends=True)
    result = []

    for line in lines:
        stripped = line.strip()
        m = BLMARK_RE.match(stripped)
        if m:
            pid = int(m.group(1), 16)
            iwidths = [int(x) for x in m.group(2).split(",")]
            if pid < len(patterns):
                stripped_lines = patterns[pid]["stripped_lines"]
                for sl, iw in zip(stripped_lines, iwidths):
                    result.append(" " * iw + sl + "\n")
            else:
                result.append(line)
        else:
            result.append(line)

    return "".join(result)


# ============================================================
#  FULL PIPELINE CODEC
# ============================================================

def encode_full_pipeline(html, template, css_patterns, line_patterns,
                         use_template=True, use_css=True, use_lines=True):
    pre_junk, aligned, post_junk = align_article(html)
    result = aligned

    if use_template:
        ra = template["region_a"]
        rb = template["region_b"]
        rc = template["region_c"]
        close_pos = result.find("</title>", len(ra))
        if close_pos >= 0:
            title = result[len(ra):close_pos]
            rest = result[close_pos + len("</title>"):]
            has_close = True
        else:
            title = result[len(ra):]
            rest = ""
            has_close = False
        after_b = rest[len(rb):] if rest.startswith(rb) else rest
        middle = after_b[:-len(rc)] if rc and after_b.endswith(rc) else after_b
    else:
        title = ""
        middle = result
        has_close = False

    if use_css and css_patterns:
        middle = apply_css_encode(middle, css_patterns)

    if use_lines and line_patterns:
        middle = apply_block_encode(middle, line_patterns)

    return {
        "pre_junk": pre_junk,
        "title": title,
        "middle": middle,
        "post_junk": post_junk,
        "has_close": has_close,
        "has_template": use_template,
    }


def decode_full_pipeline(encoded, template, css_table, line_patterns):
    middle = encoded["middle"]

    if line_patterns:
        middle = apply_block_decode(middle, line_patterns)

    if css_table:
        middle = apply_css_decode(middle, css_table)

    if encoded.get("has_template"):
        result = template["region_a"] + encoded["title"]
        if encoded.get("has_close", True):
            result += "</title>"
        result += template["region_b"] + middle + template["region_c"]
    else:
        result = middle

    return encoded["pre_junk"] + result + encoded["post_junk"]


def serialized_size(enc):
    total = 2
    for key in ["pre_junk", "title", "middle", "post_junk"]:
        total += 4 + len(enc[key].encode("utf-8"))
    return total


def serialize_encoded(enc):
    flags = (1 if enc.get("has_close", True) else 0) | \
            (2 if enc.get("has_template", True) else 0)
    parts = [struct.pack("<B", flags)]
    for key in ["pre_junk", "title", "middle", "post_junk"]:
        val = enc[key].encode("utf-8")
        parts.append(struct.pack("<I", len(val)))
        parts.append(val)
    return b"".join(parts)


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


def serialize_line_table(line_patterns):
    """Serializa padroes multi-linha (stripped, sem indentacao)."""
    parts = [b"LN02", struct.pack("<H", len(line_patterns))]
    for pid, pat in enumerate(line_patterns):
        content = "\n".join(pat["stripped_lines"])
        content_b = content.encode("utf-8")
        parts.append(struct.pack("<H", pid))
        parts.append(struct.pack("<H", len(pat["stripped_lines"])))
        parts.append(struct.pack("<I", len(content_b)))
        parts.append(content_b)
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
    parser = argparse.ArgumentParser(
        description="PoC Fase 4 v2: Multi-Line Pattern + Template + CSS"
    )
    parser.add_argument("--zim", required=True)
    parser.add_argument("--sample", type=int, default=500)
    parser.add_argument("--min-articles", type=int, default=10)
    parser.add_argument("--min-line-pct", type=float, default=0.90)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    print("=" * 70)
    print("  PoC FASE 4 v2: MULTI-LINE PATTERNS + TEMPLATE + CSS")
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
    print("FASE 2: Alinhando...")
    t0 = time.perf_counter()
    aligned_data = [align_article(html) for html in originals]
    aligned_texts = [d[1] for d in aligned_data]
    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")
    print()

    # ---- TEMPLATE ----
    print("FASE 3: Template multi-regiao...")
    t0 = time.perf_counter()
    template = discover_template(aligned_texts)
    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")
    ra_b = len(template["region_a"].encode("utf-8"))
    rb_b = len(template["region_b"].encode("utf-8"))
    rc_b = len(template["region_c"].encode("utf-8"))
    print(f"   A: {ra_b}B | B: {rb_b}B | C: {rc_b}B | Total: {(ra_b+rb_b+rc_b)/1024:.1f} KB")
    print()

    # ---- CSS PATTERNS ----
    print("FASE 4a: CSS patterns...")
    t0 = time.perf_counter()
    css_patterns = discover_css_patterns(articles, args.min_articles)
    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")
    css_total = sum(p["bytes_per_article"] * p["article_count"]
                    for p in css_patterns.values())
    print(f"   Padroes: {len(css_patterns)}, bytes totais: {css_total / 1024:.0f} KB")
    print()

    # ---- MULTI-LINE PATTERNS (NOVO) ----
    print("FASE 4b: Multi-line patterns...")
    t0 = time.perf_counter()
    line_patterns = discover_multiline_patterns(
        aligned_texts,
        min_pct=args.min_line_pct,
    )
    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")
    print()

    if not line_patterns:
        print("   Nenhum padrao multi-linha encontrado.")
        sys.exit(0)

    # ---- REPORT ----
    print("-" * 70)
    print(f"  TOP 25 PADROES MULTI-LINHA (>= {args.min_line_pct * 100:.0f}%)")
    print("-" * 70)
    print(f"  {'#':<4} {'LINHAS':<8} {'ARTIGOS':<10} {'BYTES/BLOCO':<13} "
          f"{'TOTAL KB':<10} {'PREVIEW'}")

    total_line_savings = 0
    for rank, pat in enumerate(line_patterns[:25], 1):
        block_bytes = sum(len(l.encode("utf-8")) for l in pat["original_lines"])
        total = block_bytes * pat["article_count"]
        total_line_savings += total
        preview = pat["stripped_lines"][0][:50]
        if len(pat["stripped_lines"][0]) > 50:
            preview += "..."
        n_lines = len(pat["stripped_lines"])
        print(f"  {rank:<4} {n_lines:<8} {pat['article_count']:<10} "
              f"{block_bytes:<13} {total / 1024:<10.1f} {preview}")
        if n_lines > 1:
            for sl in pat["stripped_lines"][1:3]:
                p2 = sl[:55]
                if len(sl) > 55:
                    p2 += "..."
                print(f"       {'':8} {'':10} {'':13} {'':10} + {p2}")
            if n_lines > 3:
                print(f"       {'':8} {'':10} {'':13} {'':10}   ...+{n_lines - 3} mais")

    print()
    total_all = sum(
        sum(len(l.encode("utf-8")) for l in p["original_lines"]) * p["article_count"]
        for p in line_patterns
    )
    print(f"  Total de padroes       : {len(line_patterns)}")
    print(f"  Economia total (pre-Z) : {total_all / 1024:.0f} KB")
    print()

    # ---- ENCODE: 8 CENARIOS ----
    print("FASE 5: Encode (8 cenarios)...")
    t0 = time.perf_counter()

    css_table = {pid: info["full_block"] for pid, info in css_patterns.items()}

    scenario_cfg = [
        ("Original",         False, False, False),
        ("S1: CSS",          False, True,  False),
        ("S2: Template",     True,  False, False),
        ("S3: MultiLine",    False, False, True),
        ("S1+2: CSS+Tmpl",  True,  True,  False),
        ("S1+3: CSS+Multi",  False, True,  True),
        ("S2+3: Tmpl+Multi", True,  False, True),
        ("S1+2+3: Todos",    True,  True,  True),
    ]

    all_encoded = {}
    for nome, ut, uc, ul in scenario_cfg:
        encoded = [
            encode_full_pipeline(html, template, css_patterns, line_patterns,
                                 use_template=ut, use_css=uc, use_lines=ul)
            for html in originals
        ]
        all_encoded[nome] = encoded

    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")

    # Tamanhos
    print()
    print("-" * 60)
    print(f"  {'CENARIO':<25} {'TAMANHO':<12} {'%':<8} {'ECONOMIA'}")
    print("-" * 60)

    orig_size = sum(len(html.encode("utf-8")) for html in originals)
    for nome, _, _, _ in scenario_cfg:
        enc = all_encoded[nome]
        sz = sum(serialized_size(e) for e in enc)
        pct = sz / orig_size * 100
        saving = orig_size - sz
        print(f"  {nome:<25} {sz / 1024 / 1024:<12.2f} {pct:<8.1f} "
              f"-{saving / 1024:.0f} KB")

    print("-" * 60)
    print()

    # ---- ROUND-TRIP ----
    print("FASE 6: Round-trip validation...")
    t0 = time.perf_counter()

    all_ok = True
    for nome, ut, uc, ul in scenario_cfg:
        if nome == "Original":
            continue

        ok = 0
        fail = 0
        fail_example = None
        for i in range(n):
            decoded = decode_full_pipeline(
                all_encoded[nome][i], template, css_table, line_patterns
            )
            if decoded == originals[i]:
                ok += 1
            else:
                fail += 1
                if fail_example is None:
                    ml = min(len(originals[i]), len(decoded))
                    pos = next(
                        (j for j in range(ml) if originals[i][j] != decoded[j]), ml
                    )
                    ctx_o = repr(originals[i][max(0, pos - 30):pos + 30])
                    ctx_d = repr(decoded[max(0, pos - 30):pos + 30])
                    fail_example = (
                        f"{nome} artigo {i}: pos {pos}, "
                        f"len orig={len(originals[i])} dec={len(decoded)}\n"
                        f"      orig: {ctx_o}\n      dec : {ctx_d}"
                    )

        status = "OK" if fail == 0 else f"FALHA({fail})"
        print(f"   {nome:<25} {ok}/{n} {status}")
        if fail > 0:
            all_ok = False
            print(f"      {fail_example}")

    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")

    if not all_ok:
        print()
        print("   >>> CORRIGIR ANTES DE PROSSEGUIR.")
        sys.exit(1)
    print()
    print("   >>> TODOS LOSSLESS VALIDADOS.")
    print()

    # ---- COMPRESSAO ----
    print("FASE 7: Compressao comparativa...")

    dict_path = find_dict()
    if dict_path:
        print(f"   Dicionario: {dict_path.name}")
    compressors = build_compressors(dict_path)

    tmpl_bytes = serialize_template(template)
    css_bytes_ser = serialize_css_table(css_patterns) if css_patterns else b""
    line_bytes_ser = serialize_line_table(line_patterns) if line_patterns else b""

    overheads = {
        "Original": 0,
        "S1: CSS": len(css_bytes_ser),
        "S2: Template": len(tmpl_bytes),
        "S3: MultiLine": len(line_bytes_ser),
        "S1+2: CSS+Tmpl": len(css_bytes_ser) + len(tmpl_bytes),
        "S1+3: CSS+Multi": len(css_bytes_ser) + len(line_bytes_ser),
        "S2+3: Tmpl+Multi": len(tmpl_bytes) + len(line_bytes_ser),
        "S1+2+3: Todos": len(tmpl_bytes) + len(css_bytes_ser) + len(line_bytes_ser),
    }

    print(f"   Template table : {len(tmpl_bytes)} bytes")
    print(f"   CSS table      : {len(css_bytes_ser)} bytes")
    print(f"   Line table     : {len(line_bytes_ser)} bytes")
    print()

    results = {}
    for nome, _, _, _ in scenario_cfg:
        enc = all_encoded[nome]
        data_bytes = [serialize_encoded(e) for e in enc]
        oh = overheads[nome]

        for level in [9, 19]:
            cctx = compressors[level]
            total_raw = 0
            total_comp = 0
            for raw in data_bytes:
                total_raw += len(raw)
                total_comp += len(cctx.compress(raw))
            results[(nome, level)] = {
                "raw": total_raw,
                "comp": total_comp,
                "oh": oh,
                "total": total_comp + oh,
                "ratio": total_comp / max(total_raw, 1) * 100,
            }

    print("-" * 82)
    print(f"  {'CENARIO':<25} {'Zstd-9':<10} {'%':<7} {'+OH-9':<10} "
          f"{'Zstd-19':<10} {'+OH-19':<10}")
    print("-" * 82)

    for nome, _, _, _ in scenario_cfg:
        r9 = results[(nome, 9)]
        r19 = results[(nome, 19)]
        print(
            f"  {nome:<25} "
            f"{r9['comp'] / 1024 / 1024:<10.2f} "
            f"{r9['ratio']:<7.1f} "
            f"{r9['total'] / 1024 / 1024:<10.2f} "
            f"{r19['comp'] / 1024 / 1024:<10.2f} "
            f"{r19['total'] / 1024 / 1024:<10.2f}"
        )
    print("-" * 82)
    print()

    # ---- GANHO REAL ----
    print("=" * 70)
    print("  GANHO REAL (vs Original Zstd-9)")
    print("=" * 70)
    print()

    baseline = results[("Original", 9)]["total"]

    key_scenarios = [
        ("Original Zstd-9 (baseline)", "Original", 9),
        ("Original Zstd-19", "Original", 19),
        ("S1: CSS + Zstd-9", "S1: CSS", 9),
        ("S2: Template + Zstd-9", "S2: Template", 9),
        ("S3: MultiLine + Zstd-9", "S3: MultiLine", 9),
        ("S1+2+3: Todos + Zstd-9", "S1+2+3: Todos", 9),
        ("S1+2+3: Todos + Zstd-19", "S1+2+3: Todos", 19),
    ]

    for label, nome, level in key_scenarios:
        val = results[(nome, level)]["total"]
        saving = baseline - val
        pct = saving / max(baseline, 1) * 100
        bar = "#" * max(0, int(pct / 2))
        print(f"  {label:<30} {val / 1024 / 1024:.2f} MB  ({pct:+.1f}%) {bar}")

    print()

    best_key = min(results, key=lambda k: results[k]["total"])
    best = results[best_key]
    best_saving = baseline - best["total"]
    best_pct = best_saving / max(baseline, 1) * 100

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
    print("  BREAKDOWN: CONTRIBUICAO ISOLADA DE CADA FASE")
    print("-" * 70)
    print()

    f1 = baseline - results[("S1: CSS", 9)]["total"]
    f2 = baseline - results[("S2: Template", 9)]["total"]
    f3 = baseline - results[("S3: MultiLine", 9)]["total"]
    f_all = baseline - results[("S1+2+3: Todos", 9)]["total"]
    synergy = f_all - (f1 + f2 + f3)

    print(f"  Fase 1 (CSS) isolada       : -{f1 / 1024:.0f} KB")
    print(f"  Fase 2 (Template) isolada  : -{f2 / 1024:.0f} KB")
    print(f"  Fase 3 (MultiLine) isolada : -{f3 / 1024:.0f} KB")
    print(f"  Soma isolada               : -{(f1 + f2 + f3) / 1024:.0f} KB")
    print(f"  Todos combinado            : -{f_all / 1024:.0f} KB")
    print(f"  Sinergia (comb - soma)     : {synergy / 1024:+.0f} KB")
    print()

    # ---- VEREDICTO ----
    if best_pct > 30:
        v = "EXCELENTE. Pipeline completo = ganho massivo."
    elif best_pct > 20:
        v = "OTIMO. Pattern macro completo entrega ganho significativo."
    elif best_pct > 10:
        v = "BOM. Pipeline justifica implementacao."
    else:
        v = "MODERADO. Considerar trade-off complexidade vs ganho."

    print(f"  >>> {v}")
    print()


if __name__ == "__main__":
    main()