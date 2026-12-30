# tests/teste_categories_html.py
# -*- coding: utf-8 -*-
"""
Passo 0 do HTML cru: valida a extração de título + categorias no formato
padrão da Wikipedia, em caixa-preta (sem ZIM). Prova que o regex pega o
nome EXATO (multi-palavra, minúsculas, múltiplas categorias) — o que o
clean_text não conseguia.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.houses.benzaiten_gui.handlers import (
    harvest_categories_from_html, harvest_title_from_html,
)

G, R, C, W, D, RST = "\x1b[32m", "\x1b[31m", "\x1b[36m", "\x1b[37m", "\x1b[2m", "\x1b[0m"
ok = True
def check(cond, msg):
    global ok
    print(f"   {G if cond else R}{'✔' if cond else '✘'} {msg}{RST}")
    ok &= bool(cond)

# HTML sintético no formato padrão da Wikipedia (catlinks + firstHeading)
HTML_OXIDE = """
<html><head><title>Oxide - Wikipedia</title></head>
<body>
<h1 id="firstHeading" class="firstHeading mw-first-heading">Oxide</h1>
<div id="bodyContent"><p>An oxide is a chemical compound.</p></div>
<div id="catlinks" class="catlinks">
  <div id="mw-normal-catlinks" class="mw-normal-catlinks">
    <a href="/wiki/Special:Categories" title="Special:Categories">Categories</a>:
    <ul>
      <li><a href="/wiki/Category:Oxides" title="Category:Oxides">Oxides</a></li>
      <li><a href="/wiki/Category:Anions" title="Category:Anions">Anions</a></li>
      <li><a href="/wiki/Category:Oxygen_compounds" title="Category:Oxygen compounds">Oxygen compounds</a></li>
    </ul>
  </div>
</div>
</body></html>
"""

HTML_FICTIONAL = """
<html><head><title>Fictional materials – Wikipédia</title></head>
<body><h1 id="firstHeading">Fictional materials</h1>
<div id="mw-normal-catlinks"><ul>
  <li><a href="/wiki/Category:Fictional_materials" title="Category:Fictional materials">Fictional materials</a></li>
  <li><a href="/wiki/Category:Fiction_about_physics" title="Category:Fiction about physics">Fiction about physics</a></li>
</ul></div></body></html>
"""

HTML_NO_CAT = "<html><head><title>Stub</title></head><body><h1 id='firstHeading'>Stub</h1><p>Empty.</p></body></html>"

print(f"{C}🔬 EXTRAÇÃO DO HTML CRU (caixa-preta, passo 0){RST}\n")

print(f"{W}(a) Título real:{RST}")
check(harvest_title_from_html(HTML_OXIDE) == "Oxide", "'Oxide - Wikipedia' → 'Oxide' (sufixo removido)")
check(harvest_title_from_html(HTML_FICTIONAL) == "Fictional materials", "'Fictional materials – Wikipédia' → 'Fictional materials'")
check(harvest_title_from_html(HTML_NO_CAT) == "Stub", "firstHeading sem sufixo → 'Stub'")
check(harvest_title_from_html("") == "", "HTML vazio → '' (não inventa)")

print(f"\n{W}(b) Categorias reais (nome exato do link):{RST}")
cats_oxide = harvest_categories_from_html(HTML_OXIDE)
check(cats_oxide == ["Oxides", "Anions", "Oxygen compounds"],
      f"Oxide → {cats_oxide} (multi-palavra 'Oxygen compounds' intacta)")
cats_fic = harvest_categories_from_html(HTML_FICTIONAL)
check(cats_fic == ["Fictional materials", "Fiction about physics"],
      f"Fictional → {cats_fic} (minúsculas preservadas)")
check(harvest_categories_from_html(HTML_NO_CAT) == [], "sem catlinks → [] (não inventa)")

print(f"\n{W}(c) Fallback por href (se o ZIM nopic remover o title):{RST}")
HTML_HREF = '<a href="./Category:Acids" >Acids</a><a href="./Category:Salts">Salts</a>'
check(harvest_categories_from_html(HTML_HREF) == ["Acids", "Salts"],
      "href='./Category:…' → ['Acids','Salts']")

print(f"\n   {G if ok else R}{'🏆 extração do HTML cru validada' if ok else '✘ rever'}{RST}\n")
sys.exit(0 if ok else 1)