# experiments/structural_redundancy_v2.py
"""
Experimento B1 v2 — Redundancia Estrutural no HTML CRU do ZIM.
Usa a infraestrutura de extracao do proprio Thotharchive.
Fallback: zimdump CLI (kiwix-tools). NUNCA libzim (crasha em 3.12+).
Somente leitura.

Uso:
    python experiments/structural_redundancy_v2.py --zim data/zim/wikipedia_pt_computer_maxi_2026-01.zim --sample 500
"""
import re
import os
import sys
import json
import time
import struct
import subprocess
import argparse
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# =========================================================================
#  CAMADA DE EXTRACAO — 3 backends, em ordem de preferencia
# =========================================================================

def _find_zimdump() -> str | None:
    """Procura zimdump em locais conhecidos."""
    # 1. PATH
    for name in ("zimdump", "zimdump.exe"):
        try:
            r = subprocess.run(
                [name, "--help"],
                capture_output=True, timeout=5,
            )
            if r.returncode in (0, 1):
                return name
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue

    # 2. thirdparty/ do Thotharchive
    tp = PROJECT_ROOT / "thirdparty"
    for candidate in tp.rglob("zimdump*"):
        if candidate.suffix in (".exe", ""):
            return str(candidate)

    # 3. kiwix-tools no PATH comum do Windows
    for folder in (
        Path.home() / "kiwix-tools",
        Path(os.environ.get("LOCALAPPDATA", "")) / "kiwix-tools",
        Path(r"C:\tools\kiwix-tools"),
    ):
        exe = folder / "zimdump.exe"
        if exe.exists():
            return str(exe)

    return None


def _extract_via_zimdump_cli(zim_path: str, sample: int, seed: int):
    """
    Extrai artigos usando zimdump CLI (subprocess).
    Retorna lista de dicts com 'title', 'path', 'html'.
    """
    import random
    rng = random.Random(seed)

    zimdump = _find_zimdump()
    if not zimdump:
        return None  # sinaliza para o caller

    print(f"   Backend: zimdump ({zimdump})")

    # Listar entradas do ZIM
    print("   Listando entradas do ZIM...")
    try:
        result = subprocess.run(
            [zimdump, "listEntries", "--type", "html", zim_path],
            capture_output=True, text=True, timeout=180,
            encoding="utf-8", errors="replace",
        )
    except FileNotFoundError:
        print(f"   zimdump nao encontrado como '{zimdump}'")
        return None

    if result.returncode != 0:
        # Alguns zimdump usam sintaxe diferente
        try:
            result = subprocess.run(
                [zimdump, "list", zim_path],
                capture_output=True, text=True, timeout=180,
                encoding="utf-8", errors="replace",
            )
        except Exception:
            return None

    if not result.stdout.strip():
        print("   zimdump nao retornou entradas.")
        return None

    # Parsear saida — formato varia por versao do zimdump
    raw_lines = [l.strip() for l in result.stdout.splitlines() if l.strip()]

    # Filtrar para artigos (namespace A ou texto HTML)
    article_entries = []
    for line in raw_lines:
        # Formato tipico: "A/article_path" ou so o path
        path = line.split("\t")[-1] if "\t" in line else line
        path = path.strip().strip('"')
        if not path:
            continue
        # Artigos geralmente comecam com A/ ou estao no namespace principal
        if path.startswith("A/") or path.startswith("A\\"):
            article_entries.append(path)

    if not article_entries:
        # Tentar usar todos como fallback
        article_entries = raw_lines[:sample * 2]

    if len(article_entries) > sample:
        selected = rng.sample(article_entries, sample)
    else:
        selected = article_entries

    print(f"   Entradas encontradas: {len(article_entries)}")
    print(f"   Selecionadas: {len(selected)}")
    print("   Extraindo artigos...")

    articles = []
    for i, entry_path in enumerate(selected):
        try:
            r = subprocess.run(
                [zimdump, "show", entry_path, zim_path],
                capture_output=True, text=True, timeout=15,
                encoding="utf-8", errors="replace",
            )
            if r.returncode == 0 and r.stdout and len(r.stdout) > 50:
                articles.append({
                    "title": entry_path.split("/")[-1],
                    "path": entry_path,
                    "html": r.stdout,
                })
        except subprocess.TimeoutExpired:
            continue
        except Exception:
            continue

        if (i + 1) % 50 == 0:
            print(f"      Extraidos: {i + 1}/{len(selected)}")

    return articles


def _extract_via_native_reader(zim_path: str, sample: int, seed: int):
    """
    Leitor ZIM puro em Python (sem dependencias externas).
    Le o header ZIM, navega o diretorio, extrai artigos HTML.
    Funciona com qualquer versao do Python.
    """
    import random
    import zlib
    rng = random.Random(seed)

    print("   Backend: Leitor ZIM nativo (puro Python)")

    with open(zim_path, "rb") as f:
        # ---- HEADER ZIM (80 bytes) ----
        magic = f.read(4)
        if magic != b"ZIM\x04":
            # Tentar versao antiga
            f.seek(0)
            magic = f.read(4)
            if magic[:3] != b"ZIM":
                print(f"   ERRO: Nao e um arquivo ZIM valido (magic: {magic!r})")
                return None

        f.seek(0)
        header_data = f.read(80)
        if len(header_data) < 80:
            print("   ERRO: Header ZIM muito curto")
            return None

        # ZIM header layout (little-endian):
        # 0-3: magic (4 bytes)
        # 4-7: version (uint32)
        # 8-11: uuid (not used here)
        # ...
        # 28-31: article count (uint32)
        # 32-35: cluster count (uint32)
        # 36-39: url ptr pos (uint64)
        # 44-47: title ptr pos (uint64)
        # 52-55: cluster ptr pos (uint64)
        # 56-59: mime list pos (uint32)

        version = struct.unpack_from("<I", header_data, 4)[0]
        article_count = struct.unpack_from("<I", header_data, 28)[0]
        cluster_count = struct.unpack_from("<I", header_data, 32)[0]
        url_ptr_pos = struct.unpack_from("<Q", header_data, 36)[0]
        title_ptr_pos = struct.unpack_from("<Q", header_data, 44)[0]
        cluster_ptr_pos = struct.unpack_from("<Q", header_data, 52)[0]
        mime_list_pos = struct.unpack_from("<I", header_data, 56)[0]

        print(f"   Versao ZIM: {version}")
        print(f"   Artigos no ZIM: {article_count}")
        print(f"   Clusters: {cluster_count}")

        # ---- MIME TYPE LIST ----
        f.seek(mime_list_pos)
        mime_types = []
        while True:
            mime_bytes = b""
            while True:
                b = f.read(1)
                if not b or b == b"\x00":
                    break
                mime_bytes += b
            if not mime_bytes:
                break
            mime_types.append(mime_bytes.decode("ascii", errors="replace"))
        
        # ---- DIRETORIO DE URLS ----
        # Cada entrada de diretorio tem ~16+ bytes
        # Layout: mimetype(uint16), parameter_len(4bits), namespace(4bits),
        #         revision(uint32), redirect_index(uint32),
        #         cluster_number(uint32), blob_number(uint32),
        #         url(string), title(string), ...

        # Ler ponteiros para as entradas do diretorio
        print("   Lendo diretorio de entradas...")
        entry_ptrs = []
        f.seek(url_ptr_pos)
        for _ in range(article_count):
            ptr_data = f.read(8)
            if len(ptr_data) < 8:
                break
            ptr = struct.unpack("<Q", ptr_data)[0]
            entry_ptrs.append(ptr)

        # Amostrar
        if len(entry_ptrs) > sample:
            selected_ptrs = rng.sample(entry_ptrs, sample)
        else:
            selected_ptrs = entry_ptrs

        print(f"   Entradas para extrair: {len(selected_ptrs)}")
        print("   Extraindo artigos...")

        articles = []
        for idx, ptr in enumerate(selected_ptrs):
            try:
                f.seek(ptr)
                entry_header = f.read(16)
                if len(entry_header) < 16:
                    continue

                mime_idx = struct.unpack_from("<H", entry_header, 0)[0]
                # parameter_len and namespace packed in bytes 2-3
                ns_byte = entry_header[3]
                ns = chr(ns_byte) if 32 <= ns_byte < 127 else "?"

                # So queremos namespace 'A' (artigos) ou '-' (index principal)
                # Mas aceitamos qualquer namespace para nao perder dados

                cluster_num = struct.unpack_from("<I", entry_header, 8)[0]
                blob_num = struct.unpack_from("<I", entry_header, 12)[0]

                # Ler URL (null-terminated)
                url_bytes = b""
                while True:
                    b = f.read(1)
                    if not b or b == b"\x00":
                        break
                    url_bytes += b
                url = url_bytes.decode("utf-8", errors="replace")

                # Ler titulo (null-terminated)
                title_bytes = b""
                while True:
                    b = f.read(1)
                    if not b or b == b"\x00":
                        break
                    title_bytes += b
                title = title_bytes.decode("utf-8", errors="replace") or url

                # Verificar MIME type
                mime = mime_types[mime_idx] if mime_idx < len(mime_types) else ""
                if "text/html" not in mime and mime_idx != 0:
                    # mime_idx 0 e geralmente o primeiro type (pode ser text/html)
                    # So aceitar HTML
                    if not any(x in url.lower() for x in (".html", "wiki/")):
                        continue

                # Ler o conteudo do cluster
                # Posicao do cluster no arquivo
                f.seek(cluster_ptr_pos + cluster_num * 8)
                cluster_ptr_data = f.read(8)
                if len(cluster_ptr_data) < 8:
                    continue
                cluster_offset = struct.unpack("<Q", cluster_ptr_data)[0]

                # Ler o header do cluster (primeiro byte = tipo de compressao)
                f.seek(cluster_offset)
                cluster_info = f.read(1)
                if not cluster_info:
                    continue
                compression_type = cluster_info[0]

                # Ler offsets dos blobs dentro do cluster
                # O primeiro offset e para o blob 0, etc.
                # Cada offset e uint32
                f.seek(cluster_offset + 1)
                blob_offsets_raw = f.read((blob_num + 2) * 4)
                if len(blob_offsets_raw) < (blob_num + 2) * 4:
                    continue

                blob_start = struct.unpack_from("<I", blob_offsets_raw, blob_num * 4)[0]
                blob_end = struct.unpack_from("<I", blob_offsets_raw, (blob_num + 1) * 4)[0]
                blob_size = blob_end - blob_start

                if blob_size <= 0 or blob_size > 10_000_000:  # sanity check
                    continue

                # Ler dados do blob
                f.seek(cluster_offset + 1 + blob_start)
                # Na verdade, os offsets sao relativos ao inicio dos dados do cluster
                # Precisamos pular o header do cluster
                # Simplificacao: ler dados entre os dois offsets
                raw_blob = f.read(blob_size)
                if not raw_blob:
                    continue

                # Descomprimir se necessario
                html = None
                if compression_type == 0:
                    # Sem compressao
                    html = raw_blob.decode("utf-8", errors="ignore")
                elif compression_type == 1:
                    # Zlib
                    try:
                        html = zlib.decompress(raw_blob).decode("utf-8", errors="ignore")
                    except zlib.error:
                        # Pode ser que o offset esteja errado
                        continue
                elif compression_type in (3, 4):
                    # Zstd (3) ou LZMA2 (4) - precisariam de zstandard/lzma
                    try:
                        import zstandard as zstd
                        html = zstd.ZstdDecompressor().decompress(raw_blob).decode("utf-8", errors="ignore")
                    except Exception:
                        continue
                else:
                    continue

                if html and len(html) > 100:
                    # Verificar se realmente e HTML
                    if "<" in html and ">" in html:
                        articles.append({
                            "title": title,
                            "path": url,
                            "html": html,
                        })

            except Exception:
                continue

            if (idx + 1) % 100 == 0:
                print(f"      Processados: {idx + 1}/{len(selected_ptrs)}")

    return articles


def _extract_via_thoth_extractor(zim_path: str, sample: int, seed: int):
    """
    Usa o proprio ZIMExtractor do Thotharchive.
    Tenta extrair o HTML bruto (antes do strip).
    """
    import random
    rng = random.Random(seed)

    print("   Backend: ZIMExtractor do Thotharchive")

    try:
        from src.houses.thoth_engine.extractor import ZIMExtractor
    except ImportError as e:
        print(f"   Import falhou: {e}")
        return None

    extractor = ZIMExtractor(zim_path)

    # Coletar todos os artigos disponiveis
    print("   Coletando artigos...")
    all_articles = []
    count = 0
    for art in extractor.yield_articles():
        count += 1
        # Tentar acessar HTML bruto; fallback para clean_text
        html = art.get("html") or art.get("raw_html") or art.get("content")
        if not html:
            html = art.get("clean_text", "")
        
        if html and len(html) > 100:
            all_articles.append({
                "title": art.get("title", "?"),
                "path": art.get("path", "?"),
                "html": html,
            })

        if count % 500 == 0:
            print(f"      Escaneados: {count}, com conteudo: {len(all_articles)}")

        if len(all_articles) >= sample * 3:
            break  # ja temos o suficiente

    if not all_articles:
        print("   Nenhum artigo com conteudo encontrado.")
        return None

    # Amostrar
    if len(all_articles) > sample:
        selected = rng.sample(all_articles, sample)
    else:
        selected = all_articles

    # Verificar se tem HTML real
    html_count = sum(
        1 for a in selected
        if re.search(r'<\w+[^>]*>', a["html"])
    )
    print(f"   Artigos extraidos: {len(selected)} ({html_count} com HTML real)")

    return selected


# =========================================================================
#  ANALISE DE REDUNDANCIA
# =========================================================================

def normalize_tag(tag: str) -> str:
    """Normaliza tag, removendo valores dinamicos mas mantendo estrutura."""
    n = tag
    n = re.sub(r'href="[^"]*"', 'href="#"', n)
    n = re.sub(r"href='[^']*'", "href='#'", n)
    n = re.sub(r'src="[^"]*"', 'src="#"', n)
    n = re.sub(r"src='[^']*'", "src='#'", n)
    n = re.sub(r'id="[^"]*"', 'id="x"', n)
    n = re.sub(r'srcset="[^"]*"', 'srcset="#"', n)
    n = re.sub(r"data-[\w-]+=\"[^\"]*\"", 'data-x="#"', n)
    n = re.sub(r"title=\"[^\"]*\"", 'title="x"', n)
    n = re.sub(r"alt=\"[^\"]*\"", 'alt="x"', n)
    n = re.sub(r"style=\"[^\"]*\"", 'style="x"', n)
    n = re.sub(r'about="[^"]*"', 'about="x"', n)
    n = re.sub(r' resource="[^"]*"', ' resource="x"', n)
    return n


def analyze_html(html: str):
    """Analise completa de um HTML. Retorna dict de contadores."""
    tags_raw = re.findall(r'<[^>]+>', html)
    tags_normalized = [normalize_tag(t) for t in tags_raw]

    text = re.sub(r'<[^>]+>', '\n', html)
    text_chunks = [c.strip() for c in text.split('\n') if c.strip()]

    classes = []
    for t in tags_raw:
        for m in re.findall(r'class="([^"]*)"', t):
            classes.extend(m.split())

    tag_types = []
    for t in tags_raw:
        m = re.match(r'<(\w+)', t)
        if m:
            tag_types.append(m.group(1).lower())

    lines = [l.strip() for l in html.split('\n') if l.strip()]

    return {
        "tags_raw": tags_raw,
        "tags_normalized": tags_normalized,
        "text_chunks": text_chunks,
        "classes": classes,
        "tag_types": tag_types,
        "lines": lines,
        "html_bytes": len(html.encode("utf-8")),
        "tag_bytes": sum(len(t.encode("utf-8")) for t in tags_raw),
        "text_bytes": sum(len(c.encode("utf-8")) for c in text_chunks),
    }


def run_analysis(articles: list):
    """Executa toda a analise de redundancia nos artigos extraidos."""

    # Contadores globais
    global_tag_counter = Counter()
    global_tag_presence = Counter()
    global_class_counter = Counter()
    global_tag_type_counter = Counter()
    global_line_counter = Counter()
    global_bigram_counter = Counter()
    global_trigram_counter = Counter()
    structure_line_counter = Counter()
    text_line_counter = Counter()

    total_html_bytes = 0
    total_tag_bytes = 0
    total_text_bytes = 0
    articles_analyzed = 0
    articles_with_tags = 0

    for i, art in enumerate(articles):
        html = art["html"]
        if not html or len(html) < 50:
            continue

        data = analyze_html(html)
        articles_analyzed += 1

        total_html_bytes += data["html_bytes"]
        total_tag_bytes += data["tag_bytes"]
        total_text_bytes += data["text_bytes"]

        if data["tags_raw"]:
            articles_with_tags += 1

        seen_in_article = set()
        for t in data["tags_normalized"]:
            global_tag_counter[t] += 1
            if t not in seen_in_article:
                global_tag_presence[t] += 1
                seen_in_article.add(t)

        for c in data["classes"]:
            global_class_counter[c] += 1
        for tt in data["tag_types"]:
            global_tag_type_counter[tt] += 1

        for line in data["lines"]:
            global_line_counter[line] += 1
            if re.match(r'^<', line) and '>' in line:
                structure_line_counter[line] += 1
            elif '<' not in line:
                text_line_counter[line] += 1

        norm_tags = data["tags_normalized"]
        for j in range(len(norm_tags) - 1):
            global_bigram_counter[(norm_tags[j], norm_tags[j + 1])] += 1
        for j in range(len(norm_tags) - 2):
            global_trigram_counter[
                (norm_tags[j], norm_tags[j + 1], norm_tags[j + 2])
            ] += 1

        if (i + 1) % 100 == 0:
            print(f"   Analisados: {i + 1}/{len(articles)}")

    n = articles_analyzed
    if n == 0:
        print("ERRO: Nenhum artigo pôde ser analisado.")
        sys.exit(1)

    # ---- CALCULOS ----
    tags_in_majority = sum(
        1 for _, cnt in global_tag_presence.items() if cnt > n * 0.5
    )
    tags_in_all = sum(
        1 for _, cnt in global_tag_presence.items() if cnt >= n * 0.95
    )

    struct_repeated_bytes = 0
    struct_unique = len(structure_line_counter)
    struct_total = sum(structure_line_counter.values())
    for line, cnt in structure_line_counter.items():
        if cnt > 1:
            struct_repeated_bytes += len(line.encode("utf-8")) * (cnt - 1)

    # ---- RELATORIO ----
    print()
    print("=" * 70)
    print("  RESULTADOS: REDUNDANCIA ESTRUTURAL NO HTML CRU")
    print("=" * 70)
    print()
    print(f"  Artigos analisados           : {n}")
    print(f"  Artigos com tags HTML        : {articles_with_tags}")
    print()
    print(f"  Total bytes HTML             : {total_html_bytes / 1024 / 1024:.1f} MB")
    pct_tags = total_tag_bytes / max(total_html_bytes, 1) * 100
    pct_text = total_text_bytes / max(total_html_bytes, 1) * 100
    print(f"  Total bytes de TAGS          : {total_tag_bytes / 1024 / 1024:.1f} MB ({pct_tags:.1f}%)")
    print(f"  Total bytes de TEXTO         : {total_text_bytes / 1024 / 1024:.1f} MB ({pct_text:.1f}%)")
    print(f"  Media por artigo             : {total_html_bytes / max(n, 1) / 1024:.1f} KB")
    print()

    # ---- ANALISE 1: TAGS ----
    print("-" * 70)
    print("  ANALISE 1: REDUNDANCIA DE TAGS HTML")
    print("-" * 70)
    print(f"  Tags unicas (normalizadas)   : {len(global_tag_counter)}")
    print(f"  Tags em >=95% dos artigos    : {tags_in_all}")
    print(f"  Tags em >50% dos artigos     : {tags_in_majority}")
    print()

    top_tags = global_tag_counter.most_common(25)
    if top_tags:
        print("  TOP 25 TAGS MAIS FREQUENTES:")
        print(f"  {'#':<4} {'OCORR.':<10} {'ARTIGOS':<10} {'BYTES':<12} {'TAG'}")
        total_macro_bytes = 0
        for rank, (tag, cnt) in enumerate(top_tags, 1):
            presence = global_tag_presence.get(tag, 0)
            tag_bytes = len(tag.encode("utf-8")) * cnt
            total_macro_bytes += tag_bytes
            display = tag[:52] + "..." if len(tag) > 52 else tag
            print(
                f"  {rank:<4} {cnt:<10} {presence:<10} "
                f"{tag_bytes / 1024:<12.1f} {display}"
            )
        token_count = sum(cnt for _, cnt in top_tags)
        savings_top25 = total_macro_bytes - token_count
        print()
        print(f"  Se top 25 virassem tokens (1 byte cada):")
        print(f"    Bytes atuais : {total_macro_bytes / 1024:.0f} KB")
        print(f"    Bytes token  : {token_count / 1024:.0f} KB")
        print(f"    Economia     : {savings_top25 / 1024:.0f} KB")
    print()

    # ---- ANALISE 2: LINHAS ESTRUTURAIS ----
    print("-" * 70)
    print("  ANALISE 2: LINHAS PURAMENTE ESTRUTURAIS")
    print("-" * 70)
    print(f"  Linhas estruturais totais    : {struct_total}")
    print(f"  Linhas estruturais unicas    : {struct_unique}")
    print(f"  Linhas repetidas (excesso)   : {struct_total - struct_unique}")
    print(f"  Economia potencial (pre-Zstd): {struct_repeated_bytes / 1024:.0f} KB")
    print()

    if structure_line_counter:
        print("  TOP 15 LINHAS ESTRUTURAIS REPETIDAS:")
        for rank, (line, cnt) in enumerate(
            structure_line_counter.most_common(15), 1
        ):
            lbytes = len(line.encode("utf-8"))
            savings = lbytes * (cnt - 1)
            display = line[:68] + "..." if len(line) > 68 else line
            print(
                f"  {rank:>3}. {cnt:>6}x  {lbytes:>5} B/ln  "
                f"economia: {savings / 1024:.0f} KB"
            )
            print(f"       {display}")
    print()

    # ---- ANALISE 3: BIGRAMAS ----
    print("-" * 70)
    print("  ANALISE 3: PADROES DE TAGS CONSECUTIVAS")
    print("-" * 70)
    print(f"  Bigramas unicos              : {len(global_bigram_counter)}")
    bg_freq = sum(1 for _, c in global_bigram_counter.items() if c > 10)
    print(f"  Bigramas em >10 ocorrencias  : {bg_freq}")
    print()

    top_bigrams = global_bigram_counter.most_common(15)
    if top_bigrams:
        print("  TOP 15 BIGRAMAS:")
        total_bg_savings = 0
        for rank, ((t1, t2), cnt) in enumerate(top_bigrams, 1):
            combined = len(t1.encode("utf-8")) + len(t2.encode("utf-8"))
            savings = (combined - 2) * (cnt - 1)
            total_bg_savings += savings
            t1s = t1[:26] + "..." if len(t1) > 26 else t1
            t2s = t2[:26] + "..." if len(t2) > 26 else t2
            print(
                f"  {rank:>3}. {cnt:>6}x  comb={combined:>4}B  "
                f"economia: {savings / 1024:.0f} KB"
            )
            print(f"       {t1s}")
            print(f"       + {t2s}")
        print()
        print(f"  Economia total top 15: {total_bg_savings / 1024:.0f} KB")

    top_trigrams = global_trigram_counter.most_common(10)
    if top_trigrams and top_trigrams[0][1] > 10:
        print()
        print("  TOP 10 TRIGRAMAS:")
        for rank, ((t1, t2, t3), cnt) in enumerate(top_trigrams, 1):
            if cnt < 5:
                break
            combined = (
                len(t1.encode("utf-8"))
                + len(t2.encode("utf-8"))
                + len(t3.encode("utf-8"))
            )
            savings = (combined - 3) * (cnt - 1)
            t1s = t1[:22] + "..." if len(t1) > 22 else t1
            t2s = t2[:22] + "..." if len(t2) > 22 else t2
            t3s = t3[:22] + "..." if len(t3) > 22 else t3
            print(
                f"  {rank:>3}. {cnt:>6}x  comb={combined:>4}B  "
                f"economia: {savings / 1024:.0f} KB"
            )
            print(f"       {t1s} + {t2s} + {t3s}")
    print()

    # ---- ANALISE 4: CLASSES CSS ----
    print("-" * 70)
    print("  ANALISE 4: CLASSES CSS")
    print("-" * 70)
    print(f"  Classes unicas               : {len(global_class_counter)}")
    print()
    if global_class_counter:
        print("  TOP 25 CLASSES:")
        for rank, (cls, cnt) in enumerate(
            global_class_counter.most_common(25), 1
        ):
            cls_bytes = len(cls.encode("utf-8")) * cnt
            print(f"  {rank:>3}. {cnt:>8}x  {cls_bytes / 1024:>6.0f} KB  {cls}")
    print()

    # ---- ANALISE 5: TIPOS DE TAG ----
    print("-" * 70)
    print("  ANALISE 5: DISTRIBUICAO DE TIPOS DE TAG")
    print("-" * 70)
    total_tag_count = sum(global_tag_type_counter.values())
    print(f"  Total de tags                : {total_tag_count}")
    print()
    for tt, cnt in global_tag_type_counter.most_common(20):
        pct = cnt / max(total_tag_count, 1) * 100
        bar = "\u2588" * int(pct / 2)
        print(f"  {tt:<12} {cnt:>8} ({pct:>5.1f}%) {bar}")
    print()

    # ---- ANALISE 6: TEXTO REPETIDO ----
    print("-" * 70)
    print("  ANALISE 6: FRAGMENTOS DE TEXTO REPETIDOS")
    print("-" * 70)
    repeated_text = [
        (t, c) for t, c in text_line_counter.items()
        if c > 3 and len(t) > 20
    ]
    repeated_text.sort(key=lambda x: x[1] * len(x[0]), reverse=True)

    total_text_savings = 0
    if repeated_text:
        print(f"  Frases repetidas (>20 chars, >3x): {len(repeated_text)}")
        print()
        for rank, (text, cnt) in enumerate(repeated_text[:15], 1):
            savings = len(text.encode("utf-8")) * (cnt - 1)
            total_text_savings += savings
            display = text[:68] + "..." if len(text) > 68 else text
            print(f"  {rank:>3}. {cnt:>6}x  economia: {savings / 1024:.0f} KB")
            print(f"       {display}")
        print()
        print(f"  Economia total texto repetido: {total_text_savings / 1024:.0f} KB")
    else:
        print("  Nenhum fragmento significativamente repetido.")
    print()

    # ---- PROJECAO FINAL ----
    print("=" * 70)
    print("  PROJECAO: GANHO POTENCIAL POR PATTERN MACRO")
    print("=" * 70)
    print()

    # Cenario A: top 100 tags
    top_100_tags = global_tag_counter.most_common(100)
    bytes_top100 = sum(
        len(t.encode("utf-8")) * cnt for t, cnt in top_100_tags
    )
    cnt_top100 = sum(cnt for _, cnt in top_100_tags)
    savings_top100 = bytes_top100 - cnt_top100

    # Cenario B: linhas estruturais
    struct_token_savings = 0
    struct_tokens_count = 0
    for line, cnt in structure_line_counter.most_common(256):
        if cnt > 2:
            lbytes = len(line.encode("utf-8"))
            struct_token_savings += (lbytes - 2) * cnt
            struct_token_savings += lbytes  # custo de armazenar 1x
            struct_tokens_count += cnt

    print(f"  CENARIO A: Tokenizar top 100 tags normalizadas")
    print(f"    Ocorrencias   : {cnt_top100}")
    print(f"    Bytes atuais  : {bytes_top100 / 1024:.0f} KB")
    print(f"    Bytes token   : {cnt_top100 / 1024:.0f} KB")
    pct_a = savings_top100 / max(total_html_bytes, 1) * 100
    print(f"    Economia pura : {savings_top100 / 1024:.0f} KB ({pct_a:.1f}%)")
    print()

    print(f"  CENARIO B: Tokenizar linhas estruturais inteiras (top 256)")
    print(f"    Capturadas    : {struct_tokens_count}")
    pct_b = struct_token_savings / max(total_html_bytes, 1) * 100
    print(f"    Economia pura : {struct_token_savings / 1024:.0f} KB ({pct_b:.1f}%)")
    print()

    combined = savings_top100 + struct_token_savings
    combined_pct = combined / max(total_html_bytes, 1) * 100

    # O Zstd ja captura parte disso. Estimativa:
    # - Padroes curtos (< 20 bytes): Zstd captura ~80%
    # - Padroes longos (> 50 bytes): Zstd captura ~40%
    # Media ponderada: ~60%
    zstd_captures = 0.6
    net_pct = combined_pct * (1 - zstd_captures)

    print(f"  CENARIO COMBINADO (A + B):")
    print(f"    Economia bruta (pre-Zstd) : {combined / 1024:.0f} KB ({combined_pct:.1f}%)")
    print(f"    Zstd ja captura (~60%)    : {combined * zstd_captures / 1024:.0f} KB")
    net_kb = combined * (1 - zstd_captures) / 1024
    print(f"    GANHO LIQUIDO ESTIMADO    : {net_kb:.0f} KB ({net_pct:.1f}%)")
    print()

    if net_pct > 5:
        verdict = "SIGNIFICATIVO. Pattern macro tem potencial real."
    elif net_pct > 2:
        verdict = "MODERADO. Macro pode ajudar mas o ganho e parcial."
    else:
        verdict = (
            "BAIXO. O Zstd+dict ja captura a maior parte da redundancia."
        )

    print(f"  >>> {verdict}")
    print()

    # Amostra
    print("=" * 70)
    print("  AMOSTRA: PRIMEIROS 500 CHARS DO HTML MAIS LONGO")
    print("=" * 70)
    longest = max(articles, key=lambda a: len(a.get("html", "")))
    print(f"  Titulo: {longest['title']}")
    print(f"  Tamanho: {len(longest['html'])} bytes")
    print()
    print(longest["html"][:500])
    print("...")
    print()


# =========================================================================
#  MAIN
# =========================================================================

def main():
    parser = argparse.ArgumentParser(
        description="B1 v2: Redundancia Estrutural no HTML CRU do ZIM"
    )
    parser.add_argument(
        "--zim", required=True,
        help="Arquivo .zim ou diretorio com .zim",
    )
    parser.add_argument(
        "--sample", type=int, default=500,
        help="Quantidade de artigos para analise",
    )
    parser.add_argument("--seed", type=int, default=42, help="Seed RNG")
    parser.add_argument(
        "--backend",
        choices=["auto", "thoth", "zimdump", "native"],
        default="auto",
        help="Backend de extracao (default: auto = tenta todos)",
    )
    args = parser.parse_args()

    zim_path = Path(args.zim)

    print("=" * 70)
    print("  EXPERIMENTO B1 v2: REDUNDANCIA ESTRUTURAL (HTML CRU)")
    print("=" * 70)
    print()
    print(f"  Alvo    : {zim_path}")
    print(f"  Amostra : {args.sample}")
    print()

    # ---- COLETAR ZIMs ----
    zim_files = []
    if zim_path.is_dir():
        zim_files = sorted(zim_path.glob("*.zim"))
        if not zim_files:
            print(f"ERRO: Nenhum .zim em {zim_path}")
            sys.exit(1)
        print(f"  ZIMs encontrados: {[z.name for z in zim_files]}")
    elif zim_path.is_file():
        zim_files = [zim_path]
    else:
        print(f"ERRO: Nao encontrado: {zim_path}")
        sys.exit(1)

    # ---- EXTRAIR ARTIGOS ----
    all_articles = []
    per_zim = max(args.sample // len(zim_files), 50)

    for zim in zim_files:
        print()
        print(f"--- Extraindo de {zim.name} (amostra={per_zim}) ---")
        articles = None

        # Tentar backends em ordem
        backends_to_try = []
        if args.backend == "auto":
            backends_to_try = [
                ("thoth", _extract_via_thoth_extractor),
                ("zimdump", _extract_via_zimdump_cli),
                ("native", _extract_via_native_reader),
            ]
        elif args.backend == "thoth":
            backends_to_try = [("thoth", _extract_via_thoth_extractor)]
        elif args.backend == "zimdump":
            backends_to_try = [("zimdump", _extract_via_zimdump_cli)]
        elif args.backend == "native":
            backends_to_try = [("native", _extract_via_native_reader)]

        for name, extractor_fn in backends_to_try:
            print(f"   Tentando backend: {name}...")
            try:
                articles = extractor_fn(str(zim), per_zim, args.seed)
                if articles and len(articles) > 0:
                    # Verificar se tem HTML real
                    html_count = sum(
                        1 for a in articles
                        if re.search(r'<\w+[^>]*>', a.get("html", ""))
                    )
                    print(f"   Sucesso: {len(articles)} artigos ({html_count} com HTML)")
                    if html_count < len(articles) * 0.3:
                        print(f"   AVISO: Poucos artigos tem HTML real. Tentando proximo backend...")
                        articles = None
                        continue
                    break
                else:
                    print(f"   Backend {name}: 0 artigos. Tentando proximo...")
                    articles = None
            except Exception as e:
                print(f"   Backend {name} falhou: {e}")
                articles = None

        if articles:
            all_articles.extend(articles)
        else:
            print(f"   AVISO: Nenhum artigo extraido de {zim.name}")

    if not all_articles:
        print()
        print("ERRO: Nenhum artigo extraido de nenhum ZIM.")
        print()
        print("SUGESTOES:")
        print("  1. Instale kiwix-tools (zimdump):")
        print("     python -m doxoade setup")
        print()
        print("  2. Ou tente o backend nativo explicitamente:")
        print(f"     python {sys.argv[0]} --zim <arquivo.zim> --backend native")
        print()
        print("  3. Ou use o proprio Thotharchive (requer extractor.py funcional):")
        print(f"     python {sys.argv[0]} --zim <arquivo.zim> --backend thoth")
        sys.exit(1)

    print()
    print(f"Total de artigos coletados: {len(all_articles)}")

    # ---- ANALISAR ----
    print()
    print("FASE 2: Analisando estrutura HTML...")
    t0 = time.perf_counter()
    run_analysis(all_articles)
    elapsed = time.perf_counter() - t0
    print(f"[Analise concluida em {elapsed:.1f}s]")


if __name__ == "__main__":
    main()