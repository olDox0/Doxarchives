# tests/teste_categories_extract.py
# -*- coding: utf-8 -*-
"""
Passo 0 do protótipo de categorias: valida _extract_categories no banco real,
em caixa-preta, ANTES de mexer em schema/handler/frontend.
Prova: (a) extrai categorias reais onde existem; (b) NÃO inventa onde não existem;
(c) pega 2 palavras corretamente (não 'Michael' de 'Michael Faraday').
"""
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
from src.houses.benzaiten_gui.handlers import _extract_categories

DB = ROOT / "data" / "thoth_zstd_v8.db"
ok = True
def check(cond, msg):
    global ok
    print(f"   {G if cond else R}{'✔' if cond else '✘'} {msg}{RST}")
    ok &= bool(cond)

def main():
    if not DB.exists():
        print(f"{R}❌ banco ausente{RST}"); return 1
    s = NexusSearcher(str(DB))
    print(f"{C}🔬 EXTRAÇÃO DE CATEGORIAS (caixa-preta, passo 0){RST}\n")

    counter = Counter()
    total = with_cat = 0
    samples = {}
    for row in s.conn.execute("SELECT id, compressed_content FROM articles"):
        total += 1
        try:
            txt = s.dctx.decompress(row["compressed_content"]).decode("utf-8", "ignore")
        except Exception:
            continue
        cats = _extract_categories(txt)
        if cats:
            with_cat += 1
            for c in cats:
                counter[c] += 1
            if len(samples) < 12:
                samples[row["id"]] = cats

    print(f"{W}(a) COBERTURA{RST}  {with_cat:,} / {total:,} artigos com ≥1 categoria "
          f"({with_cat/total*100:.1f}%)\n")

    print(f"{W}(b) TOP 30 categorias extraídas (1–2 palavras):{RST}")
    for name, n in counter.most_common(30):
        print(f"      {G}{n:>4}{RST}  {W}{name}{RST}")

    print(f"\n{W}(c) AMOSTRAS por artigo:{RST}")
    for aid, cats in samples.items():
        print(f"      {D}#{aid}{RST}  {C}{cats}{RST}")

    # ── validações ────────────────────────────────────────────────────────
    print(f"\n{W}(d) VALIDAÇÕES:{RST}")
    check(with_cat > 0, "ao menos 1 artigo tem categoria extraída")
    # não-invenção: um artigo sabidamente sem Category: retorna []
    check(_extract_categories("Oxide. An oxide is a chemical compound. No categories here.") == [],
          "NÃO inventa categoria onde não existe")
    # 2 palavras: 'Michael Faraday' não vira 'Michael'
    check(_extract_categories("...Category:Michael Faraday This article is issued...") == ["Michael Faraday"],
          "'Category:Michael Faraday' → ['Michael Faraday'] (2 palavras)")
    # corte de seção: 'Category:Oxides References' → só 'Oxides'
    check(_extract_categories("...Category:Oxides References External links...") == ["Oxides"],
          "'Category:Oxides References' → ['Oxides'] (corta seção)")
    # duas categorias coladas com prefixo repetido
    check(_extract_categories("Category:Fictional materials Category:Fiction about physics") ==
          ["Fictional materials", "Fiction about physics"],
          "duas 'Category:' coladas → duas categorias")

    print(f"\n   {G if ok else R}{'🏆 extração validada — pronta pra integrar' if ok else '✘ rever'}{RST}\n")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())