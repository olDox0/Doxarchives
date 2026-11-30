# tests/teste_search_real.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.houses.benzaiten_gui.handlers import make_handlers

h = make_handlers("data/thoth_zstd_v8.db")
r = h["search"]({"query": "oxidation", "limit": 3})
res = r.get("results", [])
print(f"   {len(res)} resultado(s) para 'oxidation'")
for x in res:
    print(f"   ■ {x['title']!r}  →  {x['snippet'][:70]}…")
assert res, "search voltou vazio!"
assert all(x["title"] and x["title"] != "Sem título" for x in res), "título não extraído!"
print("🏆 search OK — título + snippet saindo do banco real.")