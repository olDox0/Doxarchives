# tests/teste_redo_css.py — prova que o denoise é linear e não trava
import time
from src.houses.benzaiten_gui.handlers import _strip_css_text


def bench(doc):
    t0 = time.perf_counter()
    _strip_css_text(doc)
    return (time.perf_counter() - t0) * 1000


# ── 1) LINEARIDADE no caso tratado (blocos start/end, como no ZIM real) ──
bloco = "Prosa real do artigo. /* start x */ .mw-parser-output .x{a:b}.y{c:d} /* end x */ "
ms200 = bench(bloco * 200)
ms2000 = bench(bloco * 2000)
print(f"   delimitadores ·  200  blocos : {ms200:7.1f} ms")
print(f"   delimitadores ·  2000 blocos : {ms2000:7.1f} ms")
assert ms2000 < ms200 * 20 + 80, (
    f"CRESCIMENTO NÃO-LINEAR: 2000={ms2000:.0f}ms vs 200={ms200:.0f}ms")

# ── 2) MA'AT: o pior caso do regex antigo NÃO pode travar ────────────────
#    (seletores emendados, SEM chave, SEM delimitador -> regex levava ~14s)
evil = " ".join(".mw-parser-output .x" for _ in range(2000)) + " sem chave nenhuma"
ms_evil = bench(evil)
print(f"   arma sem delimitador (pior caso ReDoS) : {ms_evil:7.1f} ms")
assert ms_evil < 50, f"TRAVOU no pior caso: {ms_evil:.0f}ms (ReDoS não morreu)"

# ── 3) CORRETUDE: prosa fica, CSS-texto e comentários somem ──────────────
doc = ("Amide Amide /* start u */ .a{p:q}.b{r:s} /* end u */ "
       "This article is about organic amides with the formula R-C(=O)-NR2.")
out = _strip_css_text(doc)
assert "This article is about organic amides" in out, "comeu prosa!"
assert "Amide" in out, "comeu o título!"
assert ".a{p:q}" not in out and ".b{r:s}" not in out, "CSS-texto vazou!"
assert "/* start" not in out and "/* end" not in out, "comentário vazou!"

print("   ✔ prosa preservada · CSS removido · crescimento linear · sem travamento")
print("🏆 ReDoS eliminado de vez (scanner O(N), não regex).")