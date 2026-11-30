# tests/teste_denoise_ext.py
# -*- coding: utf-8 -*-
"""
Contra-exemplo da 4ª espécie de corte de cauda (External links).
Prova duas propriedades de Ma'at:
  (corta)  seção real de links externos no rodapé some;
  (poupa)  'External links' como prosa no corpo NÃO é tocado.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.houses.benzaiten_gui.handlers import _trim_wiki_tailnav

G, R, RST = "\x1b[32m", "\x1b[31m", "\x1b[0m"
ok = True
def check(cond, msg):
    global ok
    print(f"   {G if cond else R}{'✔' if cond else '✘'} {msg}{RST}")
    ok &= bool(cond)

CORPO = ("Amides are common in nature and in proteins. They play a central "
         "role in biochemistry as peptide bonds. The amide functional group "
         "is remarkably stable against hydrolysis under physiological conditions.")

# 1) caso real #7589 — URL codificada (+) confirma o link
doc1 = CORPO + " External links Trimethyl+ammonium+compounds at the U.S. " \
               "National Library of Medicine Medical Subject Headings (MeSH)"
r1 = _trim_wiki_tailnav(doc1)
check("External links" not in r1, "rodapé com URL codificada (+) é cortado")
check("Amides are common in nature" in r1, "  …e o corpo é preservado")

# 2) caso real #6282 — 'Wikisource' confirma o link
doc2 = CORPO + " External links Wikisource has the text of the 1911 " \
               "Encyclopaedia Britannica article Carbazol. MSDS Color change."
r2 = _trim_wiki_tailnav(doc2)
check("External links" not in r2, "rodapé com Wikisource é cortado")
check("peptide bonds" in r2, "  …e o corpo é preservado")

# 3) CONTRA-EXEMPLO — 'External links' é prosa no corpo (sem sinal de link)
doc3 = ("Introduction to graph theory. External links are an important concept "
        "when studying connectivity between vertices. A graph is connected if "
        "there is a path between every pair of vertices, and the study of "
        "external links between components reveals the structure of networks.")
r3 = _trim_wiki_tailnav(doc3)
check("External links are an important concept" in r3,
      "CONTRA-EXEMPLO: 'External links' como prosa NÃO é cortado")
check("structure of networks" in r3, "  …e o fim legítimo do corpo fica")

# 4) CONTRA-EXEMPLO — frase no fim, mas sem assinatura de link
doc4 = CORPO + " For a deeper treatment, external links are discussed in chapter 9."
r4 = _trim_wiki_tailnav(doc4)
check("external links are discussed in chapter 9" in r4.lower(),
      "CONTRA-EXEMPLO: 'external links' no fim sem sinal de link NÃO é cortado")

print(f"\n   {G if ok else R}{'🏆 External links: corta o lixo, poupa a prosa.' if ok else '✘ rever'}{RST}\n")
sys.exit(0 if ok else 1)