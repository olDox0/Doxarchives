# probe_gui.py  —  rastreia onde o texto cola no pipeline da GUI
import sys
import sqlite3
import zstandard as zstd
from pathlib import Path

# Importa as funções de denoise do handlers.py
from src.houses.benzaiten_gui.handlers import (
    _strip_css_text, _strip_css_blocks, _trim_wiki_tail,
    _trim_wiki_tailnav, _extract_title, _strip_leading_title
)

DB = "data/thoth_zstd_v8.db"
DP = Path("data/thoth_dictionary.zdict")

def stat(label, s):
    import re
    n32 = s.count(' ')
    nxa = sum(1 for c in s if ord(c) == 0xA0)
    runs = re.findall(r'\S+', s)
    longest = max((len(w) for w in runs), default=0)
    print(f"   {label:<30} len={len(s):>6} sp32={n32:>5} nbsp={nxa:>3} longest={longest:>4}")
    if longest > 40:
        m = re.search(r'\S{40,}', s)
        if m:
            print(f"      ↳ emenda: {repr(s[max(0,m.start()-15):m.end()+15])}")

# Conecta ao banco
dec = (zstd.ZstdDecompressor(dict_data=zstd.ZstdCompressionDict(DP.read_bytes()))
       if DP.exists() else zstd.ZstdDecompressor())
con = sqlite3.connect(DB)
con.row_factory = sqlite3.Row

for aid, rot in [(5308, "Liquidc (DOENTE)"), (4189, "Iron oxide (SÃO)")]:
    print(f"\n{'='*74}\nREF {aid}  [{rot}]")
    
    row = con.execute(
        "SELECT title, compressed_content FROM articles WHERE id = ?", (aid,)
    ).fetchone()
    
    if not row:
        print(f"   ❌ Artigo {aid} não encontrado")
        continue
    
    # Descomprime
    raw = dec.decompress(row["compressed_content"]).decode("utf-8", "ignore")
    stat("1. DESCOMPRIMIDO (raw)     ", raw)
    
    # Pipeline de denoise (igual ao handlers.py)
    den = _strip_css_text(raw)
    stat("2. após _strip_css_text    ", den)
    
    den = _strip_css_blocks(den)
    stat("3. após _strip_css_blocks  ", den)
    
    den = _trim_wiki_tail(den)
    stat("4. após _trim_wiki_tail    ", den)
    
    den = _trim_wiki_tailnav(den)
    stat("5. após _trim_wiki_tailnav ", den)
    
    title = _extract_title(den) or row["title"] or "Sem título"
    print(f"   title extraído: {title!r}")
    
    body = _strip_leading_title(den, title)
    stat("6. após _strip_leading_title", body)
    
    print(f"\n   ── PRIMEIROS 200 chars do body ──")
    print(f"   {repr(body[:200])}")

con.close()