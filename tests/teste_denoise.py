# tests/teste_denoise.py
# -*- coding: utf-8 -*-
"""
Prova de contrato do denoise + extração de título (v3).
Alimenta os casos REAIS que o log do teste_search_real mostrou
('Oxide Oxide', 'Iron oxide Iron oxide', 'var(--color-base)!important}}')
e asserção por asserção. Sem banco, sem GUI — pura lógica.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.houses.benzaiten_gui.handlers import (
    _extract_title, _strip_css_text, _strip_css_blocks, _trim_wiki_tail,
)

G, R, C, RST = "\x1b[32m", "\x1b[31m", "\x1b[36m", "\x1b[0m"
ok_all = True

def check(cond, msg):
    global ok_all
    print(f"   {G if cond else R}{'✔' if cond else '✘'} {msg}{RST}")
    ok_all &= bool(cond)
    return bool(cond)

def denoise(s):
    return _strip_css_blocks(_strip_css_text(s))

print(f"{C}── extração de título (casos reais do log){RST}")
check(_extract_title("Oxide Oxide This article is about organic amides") == "Oxide",
      "'Oxide Oxide …'  ->  'Oxide'")
check(_extract_title("Iron oxide Iron oxide Iron oxides are chemical compounds") == "Iron oxide",
      "'Iron oxide Iron oxide …'  ->  'Iron oxide'")
check(_extract_title("Suboxide Suboxide Suboxides are a class of oxides") == "Suboxide",
      "'Suboxide Suboxide …'  ->  'Suboxide'")
check(_extract_title("Metalloid Metalloid A metalloid is a type of chemical element") == "Metalloid",
      "'Metalloid Metalloid …'  ->  'Metalloid'")
check(_extract_title("Site de notícias falsas Site de notícias falsas Sites de notícias") == "Site de notícias falsas",
      "título de 4 palavras duplicado  ->  intacto")
check(_extract_title("Ogg Ogg é um formato livre de encapsulamento") == "Ogg",
      "sem duplicação? não — mas com:  ->  'Ogg'")
check(_extract_title("Amide In organic chemistry an amide is a compound") == "Amide",
      "SEM duplicação (caso raro): corta na stop-word  ->  'Amide'")

print(f"\n{C}── denoise de CSS-texto (o que o scanner antigo deixava vazar){RST}")
# resíduo 1: regra órfã com var()/!important (sem /* start/end */)
r1 = denoise("prosa antes .mw-parser-output .x{color:var(--color-base)!important} prosa depois")
check("var(--color-base)" not in r1 and "!important" not in r1,
      "come '.mw-…{…var(…)!important}'")
check("prosa antes" in r1 and "prosa depois" in r1,
      "preserva a prosa dos dois lados")

# resíduo 2: @media aninhado (o recuo tem que pular os ( ) do @media)
r2 = denoise("texto @media(max-width:768px){.y{z:w}} mais texto")
check("@media" not in r2 and "max-width" not in r2 and "{.y{z:w}}" not in r2,
      "come '@media(…){…}' inteiro, incluindo os parênteses")
check("texto" in r2 and "mais texto" in r2, "preserva prosa ao redor do @media")

# resíduo 3: bloco com /* start/end */ (1ª passada) + regra órfã (2ª passada) juntos
r3 = denoise("Amide Amide /* start u */ .a{p:q} /* end u */ "
             ".b{color:var(--c)!important} In organic chemistry an amide.")
check("/* start" not in r3 and ".a{p:q}" not in r3, "1ª passada come o bloco delimitado")
check("var(--c)" not in r3 and "!important" not in r3, "2ª passada come a regra órfã")
check("In organic chemistry an amide" in r3, "prosa real sobrevive")

# segurança: fórmula / conjunto NÃO-CSS dentro de chaves é preservado (miolo sem ':')
r4 = denoise("o conjunto {x | x > 0} é vazio")
check("{x | x > 0}" in r4 or "x | x > 0" in r4, "fórmula sem ':' NÃO é comida (anti-falso-positivo)")

# linearidade: o pior caso (milhares de '{' sem fechar) não trava
evil = ".x{ " * 5000 + "prosa final"
import time
evil200  = ".x{ " * 200  + "prosa final"
evil2000 = ".x{ " * 2000 + "prosa final"
t0 = time.perf_counter(); _strip_css_blocks(evil200);  ms200  = (time.perf_counter() - t0) * 1000
t0 = time.perf_counter(); _strip_css_blocks(evil2000); ms2000 = (time.perf_counter() - t0) * 1000
print(f"   chaves órfãs ·  200  : {ms200:7.1f} ms")
print(f"   chaves órfãs ·  2000 : {ms2000:7.1f} ms")
ok_all &= check(ms200  < 100, f"200 órfãs rápido ({ms200:.1f} ms)")
ok_all &= check(ms2000 < ms200 * 20 + 80,
                f"CRESCIMENTO LINEAR: 2000={ms2000:.0f}ms vs 200={ms200:.0f}ms (O(N²) morto)")

# ── corte de rodapé por marcadores (a ideia do Chief) ───────────────────
print(f"\n{C}── corte de rodapé (marcadores padronizados da Wikipedia){RST}")
doc = ("Amide Amide In organic chemistry an amide is a compound with the "
       "general formula R-C(=O)-NR2. Amides are common in nature. "
       "This article is issued from Wikipedia. The text is available under "
       "the Creative Commons License. v t e Amides Navigation menu")
cut = _trim_wiki_tail(doc)
check("issued from Wikipedia" not in cut, "rodapé legal removido")
check("Navigation menu" not in cut,        "navbox-texto do rodapé removido")
check("Amides are common in nature" in cut, "conteúdo útil preservado")
check(_trim_wiki_tail("prosa simples sobre amidas, sem rodapé") ==
      "prosa simples sobre amidas, sem rodapé", "sem marcador -> texto intacto")
# variante PT
pt = "Óxido é um composto. Este artigo é emitido pela Wikipedia. Ligações externas."
check("emitido pela Wikipedia" not in _trim_wiki_tail(pt), "marcador PT removido")
check("Óxido é um composto" in _trim_wiki_tail(pt),        "conteúdo PT preservado")