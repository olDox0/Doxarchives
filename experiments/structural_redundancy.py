# experiments/structural_redundancy.py
"""
Experimento B1 — Quantificacao de Redundancia Estrutural.
Analisa artigos HTML do ZIM/banco para medir quanto da estrutura
se repete entre artigos. Le somente.

Uso:
    python experiments/structural_redundancy.py --db data/thoth.db --sample 1000
"""
import sqlite3
import re
import sys
import argparse
from collections import Counter, defaultdict
from pathlib import Path

try:
    import zstandard as zstd
except ImportError:
    print("ERRO: pip install zstandard")
    sys.exit(1)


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
    return dicts[0] if dicts else None


def load_decompressor(db_path: Path):
    dict_path = find_dict(db_path)
    if dict_path:
        with open(dict_path, "rb") as f:
            dict_obj = zstd.ZstdCompressionDict(f.read())
        return zstd.ZstdDecompressor(dict_data=dict_obj)
    return zstd.ZstdDecompressor()


def extract_structure(html: str):
    """
    Separa HTML em:
    - linhas_de_tags: tags puras com atributos (a estrutura)
    - conteudo_textual: texto entre tags
    Retorna (tags_lines, text_chunks, total_lines)
    """
    # Extrair tags
    tags = re.findall(r'<[^>]+>', html)
    # Extrair texto (entre tags)
    text = re.sub(r'<[^>]+>', '\n', html)
    text_chunks = [t.strip() for t in text.split('\n') if t.strip()]
    
    return tags, text_chunks, len(html.split('\n'))


def normalize_tag(tag: str) -> str:
    """
    Normaliza tag removendo valores dinamicos mas mantendo a estrutura.
    Ex: <a href="wiki/Oxide"> -> <a href="wiki/_">
    """
    # Substituir href/src values
    normalized = re.sub(r'href="[^"]*"', 'href="_"', tag)
    normalized = re.sub(r'src="[^"]*"', 'src="_"', normalized)
    normalized = re.sub(r'id="[^"]*"', 'id="_"', normalized)
    # Manter class (e estrutural)
    return normalized


def main():
    parser = argparse.ArgumentParser(description="B1: Redundancia Estrutural")
    parser.add_argument("--db", default="data/thoth_zstd_v8.db", help="Caminho do banco")
    parser.add_argument("--sample", type=int, default=1000, help="Qtd de artigos")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"ERRO: Banco nao encontrado: {db_path}")
        sys.exit(1)

    dctx = load_decompressor(db_path)

    print(f"Banco   : {db_path}")
    print(f"Amostra : {args.sample}")
    print()

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        """SELECT id, title, compressed_content, raw_size
           FROM articles
           WHERE compressed_content IS NOT NULL
             AND length(compressed_content) > 200
           ORDER BY RANDOM()
           LIMIT ?""",
        (args.sample,),
    ).fetchall()
    conn.close()

    if not rows:
        print("ERRO: Nenhum artigo encontrado.")
        sys.exit(1)

    print(f"Artigos coletados: {len(rows)}")
    print("Descomprimindo e analisando...")

    # ---- ANALISE 1: Tags como linhas ----
    tag_lines_counter = Counter()      # tag normalizada -> contagem
    tag_lines_set_per_article = []     # set de tags por artigo
    total_tag_bytes = 0
    total_text_bytes = 0
    total_html_bytes = 0
    articles_processed = 0
    all_tags_normalized = set()

    # ---- ANALISE 2: Linhas completas do HTML ----
    line_counter = Counter()           # linha completa -> contagem
    total_lines = 0
    repeated_lines = 0
    unique_lines = 0

    # ---- ANALISE 3: Padroes de 2-3 tags consecutivas ----
    bigram_counter = Counter()
    trigram_counter = Counter()

    # ---- ANALISE 4: Classes CSS mais frequentes ----
    class_counter = Counter()

    # ---- ANALISE 5: Tipos de tag ----
    tag_type_counter = Counter()

    for i, (aid, title, compressed, raw_sz) in enumerate(rows):
        try:
            html = dctx.decompress(compressed).decode("utf-8", errors="ignore")
        except Exception:
            continue

        articles_processed += 1
        total_html_bytes += len(html)

        tags, text_chunks, n_lines = extract_structure(html)
        total_lines += n_lines

        # Tags
        tag_set = set()
        for t in tags:
            normalized = normalize_tag(t)
            tag_lines_counter[normalized] += 1
            tag_set.add(normalized)
            all_tags_normalized.add(normalized)
            total_tag_bytes += len(t.encode("utf-8"))

            # Tipo de tag
            tag_match = re.match(r'<(\w+)', t)
            if tag_match:
                tag_type_counter[tag_match.group(1).lower()] += 1

            # Classes CSS
            class_match = re.findall(r'class="([^"]*)"', t)
            for cls in class_match:
                for c in cls.split():
                    class_counter[c] += 1

        tag_lines_set_per_article.append(tag_set)

        # Texto
        for chunk in text_chunks:
            total_text_bytes += len(chunk.encode("utf-8"))

        # Linhas completas do HTML
        for line in html.split('\n'):
            stripped = line.strip()
            if stripped:
                line_counter[stripped] += 1

        # Bigramas de tags
        for j in range(len(tags) - 1):
            bigram = (normalize_tag(tags[j]), normalize_tag(tags[j + 1]))
            bigram_counter[bigram] += 1
        for j in range(len(tags) - 2):
            trigram = (normalize_tag(tags[j]), normalize_tag(tags[j + 1]), normalize_tag(tags[j + 2]))
            trigram_counter[trigram] += 1

        if (i + 1) % 200 == 0:
            print(f"   Processados: {i + 1}/{len(rows)}")

    n = articles_processed
    if n == 0:
        print("ERRO: Nenhum artigo pôde ser analisado.")
        sys.exit(1)

    # ---- CALCULOS ----

    # Tags compartilhadas entre artigos
    all_articles_tags = set()
    for s in tag_lines_set_per_article:
        all_articles_tags.update(s)

    # Tags presentes em > 50% dos artigos
    tag_presence = Counter()
    for s in tag_lines_set_per_article:
        for t in s:
            tag_presence[t] += 1

    tags_in_majority = sum(1 for t, cnt in tag_presence.items() if cnt > n * 0.5)
    tags_in_all = sum(1 for t, cnt in tag_presence.items() if cnt == n)

    # Linhas repetidas
    for line, cnt in line_counter.items():
        if cnt > 1:
            repeated_lines += cnt - 1  # excesso sobre a primeira ocorrencia

    # Bytes potencialmente economizaveis por macro
    # As top 100 tags mais frequentes, se substituidas por 1 byte
    top_100_tags = tag_lines_counter.most_common(100)
    bytes_in_top_100 = sum(len(t.encode("utf-8")) * cnt for t, cnt in top_100_tags)
    bytes_if_tokenized = cnt_total = sum(cnt for _, cnt in top_100_tags)
    macro_savings = bytes_in_top_100 - bytes_if_tokenized  # 1 byte por ocorrencia

    # Bigramas mais frequentes
    top_50_bigrams = bigram_counter.most_common(50)

    # ---- RELATORIO ----
    print()
    print("=" * 70)
    print("  EXPERIMENTO B1: QUANTIFICACAO DE REDUNDANCIA ESTRUTURAL")
    print("=" * 70)
    print()

    print(f"  Artigos analisados         : {n}")
    print(f"  Total de bytes HTML         : {total_html_bytes / 1024 / 1024:.1f} MB")
    print(f"  Total de bytes de tags      : {total_tag_bytes / 1024 / 1024:.1f} MB ({total_tag_bytes / max(total_html_bytes, 1) * 100:.1f}%)")
    print(f"  Total de bytes de texto     : {total_text_bytes / 1024 / 1024:.1f} MB ({total_text_bytes / max(total_html_bytes, 1) * 100:.1f}%)")
    print(f"  Media por artigo            : {total_html_bytes / max(n, 1) / 1024:.1f} KB")
    print()

    # Analise 1: Tags
    print("-" * 70)
    print("  ANALISE 1: REDUNDANCIA DE TAGS")
    print("-" * 70)
    print(f"  Tags unicas (normalizadas)  : {len(all_tags_normalized)}")
    print(f"  Tags em 100% dos artigos    : {tags_in_all}")
    print(f"  Tags em >50% dos artigos    : {tags_in_majority}")
    print()

    # Top 20 tags mais frequentes
    print(f"  TOP 20 TAGS MAIS FREQUENTES:")
    print(f"  {'RANK':<6} {'OCORRENCIAS':<14} {'% ARTIGOS':<12} {'TAG'}")
    for rank, (tag, cnt) in enumerate(tag_lines_counter.most_common(20), 1):
        pct = cnt / max(n, 1)
        display = tag[:60] + "..." if len(tag) > 60 else tag
        print(f"  {rank:<6} {cnt:<14} {pct:<12.1f} {display}")
    print()

    # Analise 2: Linhas completas
    print("-" * 70)
    print("  ANALISE 2: LINHAS COMPLETAS DO HTML")
    print("-" * 70)
    total_line_count = sum(line_counter.values())
    unique_line_count = len(line_counter)
    print(f"  Total de linhas             : {total_line_count}")
    print(f"  Linhas unicas               : {unique_line_count}")
    print(f"  Linhas repetidas (excesso)  : {repeated_lines}")
    print(f"  Taxa de repeticao           : {repeated_lines / max(total_line_count, 1) * 100:.1f}%")
    print()

    # Linhas mais repetidas
    print(f"  TOP 10 LINHAS MAIS REPETIDAS:")
    for rank, (line, cnt) in enumerate(line_counter.most_common(10), 1):
        display = line[:70] + "..." if len(line) > 70 else line
        savings = (len(line.encode("utf-8")) - 1) * (cnt - 1)
        print(f"  {rank}. {cnt:>6}x  (economia potencial: {savings / 1024:.0f} KB)")
        print(f"     {display}")
    print()

    # Analise 3: Bigramas de tags
    print("-" * 70)
    print("  ANALISE 3: PADROES DE TAGS CONSECUTIVAS (BIGRAMAS)")
    print("-" * 70)
    print(f"  Bigramas unicos             : {len(bigram_counter)}")
    print(f"  Bigramas em >10 artigos     : {sum(1 for _, c in bigram_counter.items() if c > 10)}")
    print()

    print(f"  TOP 15 BIGRAMAS MAIS FREQUENTES:")
    for rank, ((t1, t2), cnt) in enumerate(bigram_counter.most_common(15), 1):
        t1s = t1[:30] + "..." if len(t1) > 30 else t1
        t2s = t2[:30] + "..." if len(t2) > 30 else t2
        combined_bytes = len(t1.encode("utf-8")) + len(t2.encode("utf-8"))
        savings = (combined_bytes - 2) * (cnt - 1)
        print(f"  {rank:>3}. {cnt:>6}x  (economia potencial: {savings / 1024:.0f} KB)")
        print(f"       {t1s}  +  {t2s}")
    print()

    # Analise 4: Classes CSS
    print("-" * 70)
    print("  ANALISE 4: CLASSES CSS MAIS FREQUENTES")
    print("-" * 70)
    print(f"  Classes unicas              : {len(class_counter)}")
    print()
    print(f"  TOP 20 CLASSES:")
    for rank, (cls, cnt) in enumerate(class_counter.most_common(20), 1):
        print(f"  {rank:>3}. {cnt:>8}x  {cls}")
    print()

    # Analise 5: Tipos de tag
    print("-" * 70)
    print("  ANALISE 5: DISTRIBUICAO DE TIPOS DE TAG")
    print("-" * 70)
    total_tags_count = sum(tag_type_counter.values())
    print(f"  Total de tags               : {total_tags_count}")
    print()
    for tag_type, cnt in tag_type_counter.most_common(15):
        pct = cnt / max(total_tags_count, 1) * 100
        bar = "█" * int(pct / 2)
        print(f"  {tag_type:<12} {cnt:>8} ({pct:>5.1f}%) {bar}")
    print()

    # ---- PROJECAO DE GANHO POR MACRO ----
    print("-" * 70)
    print("  PROJECAO: GANHO POTENCIAL POR TOKENIZACAO DE MACRO")
    print("-" * 70)
    print()
    print(f"  CENARIO 1: Tokenizar as top 100 tags (1 byte cada)")
    print(f"    Ocorrencias totais        : {cnt_total}")
    print(f"    Bytes atuais (tags puras) : {bytes_in_top_100 / 1024:.0f} KB")
    print(f"    Bytes apos tokenizacao    : {cnt_total / 1024:.0f} KB")
    print(f"    Economia (pre-Zstd)       : {macro_savings / 1024:.0f} KB")
    print()

    # Cenario 2: Tokenizar bigramas
    top_50_bg_bytes = sum(
        (len(t1.encode("utf-8")) + len(t2.encode("utf-8"))) * cnt
        for (t1, t2), cnt in top_50_bigrams
    )
    top_50_bg_cnt = sum(cnt for _, cnt in top_50_bigrams)
    bg_macro_savings = top_50_bg_bytes - top_50_bg_cnt * 2  # 2 bytes por bigrama

    print(f"  CENARIO 2: Tokenizar top 50 bigramas (2 bytes cada)")
    print(f"    Ocorrencias totais        : {top_50_bg_cnt}")
    print(f"    Bytes atuais              : {top_50_bg_bytes / 1024:.0f} KB")
    print(f"    Bytes apos tokenizacao    : {top_50_bg_cnt * 2 / 1024:.0f} KB")
    print(f"    Economia (pre-Zstd)       : {bg_macro_savings / 1024:.0f} KB")
    print()

    # Cenario 3: Combinado
    combined_savings = macro_savings + bg_macro_savings
    combined_pct = combined_savings / max(total_html_bytes, 1) * 100
    print(f"  CENARIO 3: Combinado (tags + bigramas)")
    print(f"    Economia total (pre-Zstd) : {combined_savings / 1024:.0f} KB ({combined_pct:.1f}% do HTML)")
    print()

    if combined_pct > 10:
        print("  >>> A REDUNDANCIA ESTRUTURAL E SIGNIFICATIVA.")
        print("      Tokenizacao de macro antes do Zstd tem potencial real.")
    elif combined_pct > 5:
        print("  >>> REDUNDANCIA MODERADA. Macro pode ajudar mas o ganho")
        print("      sera parcialmente absorvido pelo Zstd.")
    else:
        print("  >>> REDUNDANCIA BAIXA. O Zstd+dict ja captura esses padroes.")
        print("      Macro provavelmente nao compensa a complexidade.")
    print()


if __name__ == "__main__":
    main()