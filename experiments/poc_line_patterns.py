# experiments/poc_line_patterns.py
"""
PoC Fase 4 — Line-Level Pattern Replacement
=============================================
Captura linhas HTML 100% comuns entre artigos (meta tags, link tags,
div wrappers, body tags) que o template multi-regiao nao alcanca
por estarem intercaladas com conteudo variado.

Metodo:
  1. Splitar cada HTML em linhas
  2. Contar frequencia de cada linha unica
  3. Linhas em >= N% dos artigos = padroes de linha
  4. Substituir por tokens compactos
  5. Combinar com Fase 1 (CSS) + Fase 2 (Template)
  6. Validar round-trip e medir compressao

Uso:
    python experiments/poc_line_patterns.py --zim data/zim/wikipedia_pt_computer_maxi_2026-01.zim --sample 500
"""
import re
import sys
import time
import hashlib
import struct
import argparse
from collections import Counter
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
#  TEMPLATE (FASE 2 — REGIOES A, B, C)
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
#  LINE-LEVEL PATTERN DISCOVERY (FASE 4)
# ============================================================

def discover_line_patterns(aligned_texts, min_pct=0.90, min_bytes=10):
    """
    Descobre linhas que aparecem em >= min_pct dos artigos.
    Ignora linhas muito curtas (< min_bytes).
    
    IMPORTANTE: So considera linhas DENTRO do "meio" do template
    (entre region_a e region_b, ou entre region_b e region_c),
    pois as regioes A/B/C ja sao tratadas pelo template.
    
    Retorna:
        line_patterns: {line_stripped: {"original": str, "articles": int, "bytes": int}}
    """
    n = len(aligned_texts)
    min_count = int(n * min_pct)

    # Contar ocorrencias de cada linha unica
    line_counter = Counter()       # line_stripped -> count
    line_original = {}             # line_stripped -> original (com whitespace)
    line_bytes = {}                # line_stripped -> bytes

    for txt in aligned_texts:
        lines = txt.splitlines()
        seen_in_article = set()
        for line in lines:
            stripped = line.strip()
            if len(stripped) < min_bytes:
                continue
            if stripped in seen_in_article:
                continue
            seen_in_article.add(stripped)
            line_counter[stripped] += 1
            if stripped not in line_original:
                line_original[stripped] = line
                line_bytes[stripped] = len(line.encode("utf-8"))

    # Filtrar por frequencia minima
    patterns = {}
    for stripped, count in line_counter.items():
        if count >= min_count:
            patterns[stripped] = {
                "original": line_original[stripped],
                "articles": count,
                "bytes": line_bytes[stripped],
            }

    return patterns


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
            patterns[pid] = {
                **info,
                "article_count": count,
            }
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
#  LINE PATTERN ENCODE/DECODE
# ============================================================

# Token format: «LN:X» where X is a 1-2 char hex index
# Using « and » because they won't appear in HTML
LMARK_RE = re.compile(r'«LN:([0-9a-f]+)»')
LMARK_FMT = "«LN:{idx:02x}»"


def apply_line_encode(text, line_to_token, token_to_line):
    """Substitui linhas comuns por tokens."""
    lines = text.splitlines(keepends=True)
    result = []
    for line in lines:
        stripped = line.strip()
        if stripped in line_to_token:
            token = line_to_token[stripped]
            # Preservar indentacao
            indent = line[:len(line) - len(line.lstrip())]
            result.append(indent + token + "\n")
        else:
            result.append(line)
    return "".join(result)


def apply_line_decode(text, token_to_line):
    """Expande tokens para linhas originais."""
    lines = text.splitlines(keepends=True)
    result = []
    for line in lines:
        stripped = line.strip()
        m = LMARK_RE.match(stripped)
        if m:
            idx = int(m.group(1), 16)
            if idx in token_to_line:
                indent = line[:len(line) - len(line.lstrip())]
                result.append(indent + token_to_line[idx])
                if line.endswith("\n") and not token_to_line[idx].endswith("\n"):
                    result.append("\n")
                continue
        result.append(line)
    return "".join(result)


# ============================================================
#  FULL PIPELINE CODEC
# ============================================================

def encode_full_pipeline(html, template, css_patterns, line_map,
                         use_template=True, use_css=True, use_lines=True):
    """Encode completo: Template + CSS + Line patterns."""
    pre_junk, aligned, post_junk = align_article(html)
    result = aligned

    # 1. Template: extrair regioes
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

    # 2. CSS patterns no middle
    if use_css and css_patterns:
        middle = apply_css_encode(middle, css_patterns)

    # 3. Line patterns no middle
    if use_lines and line_map:
        line_to_token, token_to_line = line_map
        middle = apply_line_encode(middle, line_to_token, token_to_line)

    return {
        "pre_junk": pre_junk,
        "title": title,
        "middle": middle,
        "post_junk": post_junk,
        "has_close": has_close,
        "has_template": use_template,
    }


def decode_full_pipeline(encoded, template, css_table, token_to_line):
    """Decode completo: reverso da ordem."""
    middle = encoded["middle"]

    # 1. Line patterns (reverso)
    if token_to_line:
        middle = apply_line_decode(middle, token_to_line)

    # 2. CSS patterns (reverso)
    if css_table:
        middle = apply_css_decode(middle, css_table)

    # 3. Template (reverso)
    if encoded.get("has_template"):
        result = template["region_a"] + encoded["title"]
        if encoded.get("has_close", True):
            result += "</title>"
        result += template["region_b"] + middle + template["region_c"]
    else:
        result = middle

    return encoded["pre_junk"] + result + encoded["post_junk"]


def serialized_size(enc):
    total = 2  # flag bytes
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


def serialize_line_table(token_to_line):
    """Serializa dicionario de tokens de linha."""
    parts = [b"LN01", struct.pack("<H", len(token_to_line))]
    for idx, line in sorted(token_to_line.items()):
        line_b = line.encode("utf-8")
        parts.append(struct.pack("<H", idx))
        parts.append(struct.pack("<I", len(line_b)))
        parts.append(line_b)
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
        description="PoC Fase 4: Line-Level Pattern + Template + CSS"
    )
    parser.add_argument("--zim", required=True)
    parser.add_argument("--sample", type=int, default=500)
    parser.add_argument("--min-articles", type=int, default=10)
    parser.add_argument("--min-line-pct", type=float, default=0.90,
                        help="Minimo %% de artigos para considerar linha como padrao")
    parser.add_argument("--min-line-bytes", type=int, default=10,
                        help="Tamanho minimo da linha para ser considerada")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    print("=" * 70)
    print("  PoC FASE 4: LINE-LEVEL PATTERNS + TEMPLATE + CSS")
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

    # ---- TEMPLATE (FASE 2 original) ----
    print("FASE 3: Template multi-regiao...")
    t0 = time.perf_counter()
    template = discover_template(aligned_texts)
    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")

    ra_bytes = len(template["region_a"].encode("utf-8"))
    rb_bytes = len(template["region_b"].encode("utf-8"))
    rc_bytes = len(template["region_c"].encode("utf-8"))
    tmpl_total = ra_bytes + rb_bytes + rc_bytes
    print(f"   Regiao A: {ra_bytes} B | B: {rb_bytes} B | C: {rc_bytes} B")
    print(f"   Template total: {tmpl_total / 1024:.1f} KB")
    print()

    # ---- CSS PATTERNS (FASE 1) ----
    print("FASE 4a: CSS patterns...")
    t0 = time.perf_counter()
    css_patterns = discover_css_patterns(articles, args.min_articles)
    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")
    css_bytes = sum(p["bytes_per_article"] * p["article_count"]
                    for p in css_patterns.values())
    print(f"   Padroes: {len(css_patterns)}, bytes totais: {css_bytes / 1024:.0f} KB")
    print()

    # ---- LINE PATTERNS (FASE 4 — NOVO) ----
    print("FASE 4b: Line-level patterns (NOVO)...")
    t0 = time.perf_counter()
    line_patterns = discover_line_patterns(
        aligned_texts,
        min_pct=args.min_line_pct,
        min_bytes=args.min_line_bytes,
    )
    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")
    print()

    if not line_patterns:
        print("   Nenhum padrao de linha encontrado.")
        print(f"   Tente diminuir --min-line-pct (atual: {args.min_line_pct})")
        sys.exit(0)

    # Rankear por economia total (bytes * articles)
    ranked_lines = sorted(
        line_patterns.items(),
        key=lambda x: x[1]["bytes"] * x[1]["articles"],
        reverse=True,
    )

    total_line_savings = sum(
        info["bytes"] * info["articles"]
        for _, info in ranked_lines
    )

    print("-" * 70)
    print(f"  TOP 30 LINHAS COMUNS (>= {args.min_line_pct * 100:.0f}% dos artigos)")
    print("-" * 70)
    print(f"  {'#':<4} {'ARTIGOS':<10} {'BYTES':<8} {'TOTAL KB':<10} {'LINHA'}")

    for rank, (stripped, info) in enumerate(ranked_lines[:30], 1):
        total = info["bytes"] * info["articles"]
        preview = stripped[:65]
        if len(stripped) > 65:
            preview += "..."
        print(f"  {rank:<4} {info['articles']:<10} {info['bytes']:<8} "
              f"{total / 1024:<10.1f} {preview}")

    print()
    print(f"  Total de linhas padrao    : {len(line_patterns)}")
    print(f"  Economia total (pre-Zstd) : {total_line_savings / 1024:.0f} KB")
    print()

    # ---- CONSTRUIR MAPAS DE TOKENS ----
    # Cada linha padrao recebe um indice sequencial
    line_to_token = {}
    token_to_line = {}
    for idx, (stripped, info) in enumerate(ranked_lines):
        if idx > 255:
            break  # max 256 tokens (1 byte hex)
        token = LMARK_FMT.format(idx=idx)
        line_to_token[stripped] = token
        token_to_line[idx] = info["original"]

    print(f"  Tokens atribuidos: {len(token_to_line)}")
    print()

    # ---- ENCODE: 8 CENARIOS ----
    print("FASE 5: Encode (8 cenarios)...")
    t0 = time.perf_counter()

    line_map = (line_to_token, token_to_line)
    css_table = {pid: info["full_block"] for pid, info in css_patterns.items()}

    # Cada cenario: (nome, use_template, use_css, use_lines)
    scenario_cfg = [
        ("Original",         False, False, False),
        ("S1: CSS",          False, True,  False),
        ("S2: Template",     True,  False, False),
        ("S3: Lines",        False, False, True),
        ("S1+2: CSS+Tmpl",  True,  True,  False),
        ("S1+3: CSS+Lines",  False, True,  True),
        ("S2+3: Tmpl+Lines", True,  False, True),
        ("S1+2+3: Todos",    True,  True,  True),
    ]

    all_encoded = {}
    for nome, ut, uc, ul in scenario_cfg:
        encoded = [
            encode_full_pipeline(html, template, css_patterns, line_map,
                                 use_template=ut, use_css=uc, use_lines=ul)
            for html in originals
        ]
        all_encoded[nome] = encoded

    print(f"   Tempo: {time.perf_counter() - t0:.1f}s")

    # Tamanhos pre-compressao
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
                all_encoded[nome][i], template, css_table, token_to_line
            )
            if decoded == originals[i]:
                ok += 1
            else:
                fail += 1
                if fail_example is None:
                    ml = min(len(originals[i]), len(decoded))
                    pos = next(
                        (j for j in range(ml) if originals[i][j] != decoded[j]),
                        ml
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

    # Overheads
    tmpl_bytes = serialize_template(template)
    css_bytes_ser = serialize_css_table(css_patterns) if css_patterns else b""
    line_bytes_ser = serialize_line_table(token_to_line) if token_to_line else b""

    overheads = {
        "Original": 0,
        "S1: CSS": len(css_bytes_ser),
        "S2: Template": len(tmpl_bytes),
        "S3: Lines": len(line_bytes_ser),
        "S1+2: CSS+Tmpl": len(css_bytes_ser) + len(tmpl_bytes),
        "S1+3: CSS+Lines": len(css_bytes_ser) + len(line_bytes_ser),
        "S2+3: Tmpl+Lines": len(tmpl_bytes) + len(line_bytes_ser),
        "S1+2+3: Todos": len(tmpl_bytes) + len(css_bytes_ser) + len(line_bytes_ser),
    }

    print(f"   Template table : {len(tmpl_bytes)} bytes")
    print(f"   CSS table      : {len(css_bytes_ser)} bytes")
    print(f"   Line table     : {len(line_bytes_ser)} bytes")
    print()

    # Comprimir
    results = {}
    for nome, ut, uc, ul in scenario_cfg:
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

    # Tabela de resultados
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
        ("S3: Lines + Zstd-9", "S3: Lines", 9),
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

    # Melhor cenario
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
    f3 = baseline - results[("S3: Lines", 9)]["total"]
    f_all = baseline - results[("S1+2+3: Todos", 9)]["total"]
    synergy = f_all - (f1 + f2 + f3)

    print(f"  Fase 1 (CSS) isolada       : -{f1 / 1024:.0f} KB")
    print(f"  Fase 2 (Template) isolada  : -{f2 / 1024:.0f} KB")
    print(f"  Fase 3 (Lines) isolada     : -{f3 / 1024:.0f} KB")
    print(f"  Soma isolada               : -{(f1 + f2 + f3) / 1024:.0f} KB")
    print(f"  Todos combinado            : -{f_all / 1024:.0f} KB")
    print(f"  Sinergia (comb - soma)     : {synergy / 1024:+.0f} KB")
    if synergy < -5:
        print(f"    (negativo = sobreposicao entre fases)")
    elif synergy > 5:
        print(f"    (positivo = fases se complementam)")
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