# tests/teste_denoise_nav.py
import sys, sqlite3
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import src.houses.benzaiten_gui.handlers as H
from src.houses.thoth_engine.searcher import NexusSearcher

G, R, Y, C, RST = "\x1b[32m", "\x1b[31m", "\x1b[33m", "\x1b[36m", "\x1b[0m"

# ── 1) contra-exemplo: marcadores ambíguos NO MEIO não podem ser cortados ──
corpo = ("Amide Amide In organic chemistry an amide is a compound. "
         "See also the section on azanides. External links are listed below. "
         "Category: theory aside, the formula R-C(=O)-NR2 defines the group. "
         "Amides are common in nature and in proteins.")
out = H._trim_wiki_tailnav(corpo)
assert out == corpo, f"REGRESSÃO: corpo mutilado no meio!\n  {out!r}"
print(f"   {G}✔{RST} contra-exemplo intacto (See also / External / Category no meio)")

# ── 2) os réus reais do audit têm a cauda comida ───────────────────────────
for label, tail in [
    ("authority", "…nontoxic. Authority control databases International GND Yale LUX"),
    ("category",  "…sorted by oxidation state. Category:Oxides"),
    ("templates", "…World Refrigeration Day Template:Fire protection "
                  "Template:Home automation Template:Plumbing Template:Solar energy"),
]:
    r = H._trim_wiki_tailnav("prosa real do artigo. " + tail)
    assert "prosa real do artigo" in r, f"corpo sumiu em {label}"
    assert ("Yale LUX" not in r and "Category:Oxides" not in r
            and "Template:Solar energy" not in r), f"cauda {label} não foi cortada"
    print(f"   {G}✔{RST} cauda {label:<9} comida, corpo preservado")

# ── 3) no banco real: quantos PUNCT o Hórus aposenta? ───────────────────────
db = Path("data/thoth_zstd_v8.db")
s = NexusSearcher(str(db))
ids = [8335, 4741, 4189, 7261, 812, 6282, 4016, 7589]
_END = set(".!?;])")
antes = depois = 0
for aid in ids:
    row = s.conn.execute(
        "SELECT compressed_content FROM articles WHERE id=?", (aid,)).fetchone()
    raw = s.dctx.decompress(row[0]).decode("utf-8", "ignore")
    den = H._strip_css_blocks(H._strip_css_text(raw))
    den = H._trim_wiki_tail(den)
    t = H._extract_title(den) or ""
    fim_ant = H._strip_leading_title(den, t).rstrip()
    fim_pos = H._strip_leading_title(H._trim_wiki_tailnav(den), t).rstrip()
    if fim_ant and fim_ant[-1] not in _END: antes += 1
    if fim_pos and fim_pos[-1] not in _END: depois += 1
print(f"\n   {C}PUNCT antes/depois:{RST} {Y}{antes}{RST} → {G}{depois}{RST} "
      f"(o Hórus aposenta {antes - depois} cauda(s))")
print(f"\n   {G}🏆 cauda de navegação domada, sem sangrar o corpo.{RST}")