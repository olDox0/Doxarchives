# tests/categories_survey.py
# -*- coding: utf-8 -*-
"""
SURVEY DE CATEGORIAS — observação read-only (não reindexa, não grava banco).
============================================================================
Descomprime cada clean_text do banco e extrai o que o strip_html deixou de
'Category:…'. Mostra TRÊS coisas pra informar a decisão A/B/C dos filtros:

  (a) COBERTURA   : quantos / % artigos trazem ao menos um 'Category:'
  (b) RANK 1-word : categorias de UMA palavra (pescáveis do clean_text)
  (c) AMOSTRA SUJA: os blocos 'Category:<lixo colado>' — prova visual de que
                    o clean_text NÃO delimita nomes multi-palavra (a tag </a>
                    foi comida pelo strip). Justifica extrair do HTML cru (B-html).

Contrato idêntico ao teste_denoise_seal.py (searcher.conn + dctx) -> sei que roda.
Offline, uma passada, grava detalhe em data/forensic/categories_survey.txt.
"""
import re
import sys
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from utils.doxcolors import Fore, Style
    G, R, Y, C, W, D, RST = (Fore.GREEN, Fore.RED, Fore.YELLOW, Fore.CYAN,
                             Fore.WHITE, getattr(Fore, "DIM", ""), Style.RESET_ALL)
except Exception:
    G = R = Y = C = W = D = RST = ""

from src.houses.thoth_engine.searcher import NexusSearcher

DB = ROOT / "data" / "thoth_zstd_v8.db"
OUT = ROOT / "data" / "forensic" / "categories_survey.txt"

# (b) primeiro token após 'Category:' -> nome de 1 palavra (limpo, ranqueável)
_ONE_WORD = re.compile(r"\bCategory:\s*([A-ZÀ-ÿ][\wÀ-ÿ\-']*)")
# (c) bloco sujo: tudo após 'Category:' até nova linha / próximo 'Category:' / fim
#     limitado a 90c pra não estourar; é AMOSTRA, não extração fiel
_DIRTY = re.compile(r"\bCategory:\s*([^\n]{0,90})")


def main():
    if not DB.exists():
        print(f"{R}❌ banco ausente: {DB}{RST}"); return 1

    print(f"{C}🔬 SURVEY DE CATEGORIAS (read-only){RST}  {D}— descomprimindo acervo…{RST}")
    s = NexusSearcher(str(DB))

    one_word = Counter()      # (b)
    dirty = Counter()         # (c) amostras sujas (pra ver o padrão de colagem)
    total = 0
    with_cat = 0
    dirty_examples = []       # guarda uns blocos sujos longos pra inspeção

    for row in s.conn.execute("SELECT id, compressed_content FROM articles"):
        total += 1
        try:
            txt = s.dctx.decompress(row["compressed_content"]).decode("utf-8", "ignore")
        except Exception:
            continue
        if "Category:" not in txt and "Categoria:" not in txt:
            continue
        with_cat += 1
        for m in _ONE_WORD.finditer(txt):
            one_word[m.group(1)] += 1
        for m in _DIRTY.finditer(txt):
            blob = m.group(1).strip()
            dirty[blob] += 1
            # sujo "interessante" = tem espaço (sinal de nome colado no lixo)
            if " " in blob and len(dirty_examples) < 25:
                dirty_examples.append((row["id"], blob))

    # ── terminal: resumo ────────────────────────────────────────────────
    cov = (with_cat / total * 100) if total else 0
    print()
    print(f"{C}{'═' * 64}{RST}")
    print(f"{W}(a) COBERTURA{RST}   {with_cat:,} / {total:,} artigos têm Category: "
          f"({G}{cov:.1f}%{RST})")
    print(f"{C}{'─' * 64}{RST}")
    print(f"{W}(b) TOP 40 categorias de 1 palavra (pescáveis do clean_text):{RST}")
    for name, n in one_word.most_common(40):
        print(f"      {G}{n:>5}{RST}  {W}{name}{RST}")
    print(f"{C}{'─' * 64}{RST}")
    print(f"{W}(c) AMOSTRAS do lixo colado (prova da ambiguidade multi-palavra):{RST}")
    for aid, blob in dirty_examples[:12]:
        print(f"      {D}#{aid}{RST}  {Y}Category:{RST}{W}{blob}{RST}")
    print(f"{C}{'═' * 64}{RST}")
    print(f"{D}   ↳ leia o detalhe completo em: {OUT}{RST}")
    print()

    # ── arquivo: detalhe ────────────────────────────────────────────────
    OUT.parent.mkdir(parents=True, exist_ok=True)
    L = []
    L.append(f"SURVEY DE CATEGORIAS  ·  total={total}  com_Category={with_cat} ({cov:.1f}%)")
    L.append("")
    L.append("(b) RANKING 1-word (nome : contagem):")
    for name, n in one_word.most_common(200):
        L.append(f"   {n:>5}  {name}")
    L.append("")
    L.append("(c) BLOCOS SUJOS distintos (bloco : contagem) — top 120:")
    for blob, n in dirty.most_common(120):
        L.append(f"   {n:>4}  Category:{blob}")
    L.append("")
    L.append("(c2) EXEMPLOS sujos com id (pra abrir o artigo e conferir):")
    for aid, blob in dirty_examples:
        L.append(f"   #{aid}  Category:{blob}")
    OUT.write_text("\n".join(L), encoding="utf-8")

    # ── veredicto de observação (não decide por você) ───────────────────
    multi_word_dirty = sum(1 for _, b in dirty_examples if " " in b)
    print(f"{C}  O QUE OS DADOS DIZEM (observação, não decisão):{RST}")
    if cov > 50:
        print(f"   {G}•{RST} cobertura alta ({cov:.0f}%) → {W}há faceta pra extrair{RST}.")
    else:
        print(f"   {Y}•{RST} cobertura baixa ({cov:.0f}%) → facetas ralas; "
              f"ponderar C (multi-ZIM).")
    if multi_word_dirty:
        print(f"   {Y}•{RST} {multi_word_dirty} amostra(s) com nome COLADO no lixo → "
              f"{W}clean_text é ambíguo p/ multi-palavra{RST}.")
        print(f"     {D}→ confirma: facetas corretas exigem extrair do HTML cru (B-html),{RST}")
        print(f"     {D}  onde o </a> delimita o nome. B-clean daria só as de 1 palavra.{RST}")
    print(f"   {D}•{RST} o ranking (b) já é um preview das facetas que a B-clean entregaria.")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())