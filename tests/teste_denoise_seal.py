# tests/teste_denoise_seal.py
# -*- coding: utf-8 -*-
"""
SELO DE MA'AT — Apresentação da Fase 2.0 (camada de leitura).
Valida o PAYLOAD REAL que a GUI consome (não as funções isoladas), nos
artigos que o dossiê auditou, com regras por eixo:

  get_article (leitor) ->  E eco     : NÃO começa com o título repetido 2x+
                           N navbox  : NÃO termina em authority/Category/Template
                           L ext     : NÃO termina em 'External links' + link real
                           T título  : título real (não 'Article_N' / vazio)
  search (snippet)     ->  C css     : NÃO vaza { } var( ) !important @media mw-parser
                           T título  : idem

Tudo verde -> SELO APOSTO. Senão -> lista cada ressalva (Hórus aponta, não adivinha).
Roda contra o banco real; se ausente, sela o modo demo (ainda útil p/ C e T).
"""
import re
import sys
import html as _html
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from utils.doxcolors import Fore, Style
    G, R, Y, C, W, M = (Fore.GREEN, Fore.RED, Fore.YELLOW, Fore.CYAN, Fore.WHITE, Fore.MAGENTA)
    D = getattr(Fore, "DIM", "")
    RST, B = Style.RESET_ALL, Style.BRIGHT
except Exception:
    G = R = Y = C = W = M = D = RST = B = ""

from src.houses.benzaiten_gui.handlers import make_handlers

DB = ROOT / "data" / "thoth_zstd_v8.db"
IDS = [8335, 4741, 4189, 7261, 7589, 812, 6282, 4016]
QUERIES = ["oxide", "amide", "metalloid"]

# ── regras ────────────────────────────────────────────────────────────────
_ECO = lambda t: re.compile(re.escape(t) + r"\s+" + re.escape(t) + r"(?=\s|$)", re.I)
_NAV = re.compile(r"Authority control|Template:\w")
_NAVCAT = re.compile(r"(?<=\s)Category:[A-ZÀ-ÿ]")
_CSSLEAK = re.compile(r"\{|\}|var\(|!important|@media|mw-parser|color:")
_ARTSYN = re.compile(r"^Article_\d+$")
_EXT_PLUS = re.compile(r"\w\+\w")
_EXT_CONFIRM = ("wikisource", "pubmed", "mesh", "national library", "library of medicine")


def reader_text(html_doc):
    m = re.search(r'<article class="reader">(.*?)</article>', html_doc or "", re.S)
    body = m.group(1) if m else (html_doc or "")
    return _html.unescape(re.sub(r"<[^>]+>", "", body))


def chk_echo(txt, title):
    t = (title or "").strip()
    return True if len(t) < 2 else not _ECO(t).match(txt.lstrip())


def chk_nav(txt):
    tail = (txt or "")[-320:]
    return not (_NAV.search(tail) or _NAVCAT.search(tail))


def chk_ext(txt):
    tail = (txt or "")[-1500:].lower()
    p = tail.rfind("external links")
    if p == -1:
        return True
    ahead = tail[p + 14:p + 14 + 220]
    return not (_EXT_PLUS.search(ahead) or any(k in ahead for k in _EXT_CONFIRM))


def chk_css(snip):
    return not _CSSLEAK.search(snip or "")


def chk_title(title):
    t = (title or "").strip()
    return bool(t) and len(t) > 1 and not _ARTSYN.match(t) and t.lower() not in ("sem título", "sem titulo")


def dot(ok):
    return (G + "✔" + RST) if ok else (R + "✘" + RST)


# ── execução ──────────────────────────────────────────────────────────────
def main():
    h = make_handlers(str(DB))
    demo = "notice" in h["stats"]({})
    modo = (Y + "DEMO" + RST) if demo else (G + "REAL" + RST)
    print()
    print(C + "  ╔" + "═" * 62 + "╗" + RST)
    print(C + "  ║" + RST + B + W + "   ⚖  SELO DE MA'AT · APRESENTAÇÃO — FASE 2.0   " + RST + C + "║" + RST)
    print(C + "  ║" + RST + D + "   banco " + str(DB.name) + "  ·  modo " + modo + " " * 18 + RST + C + "║" + RST)
    print(C + "  ╚" + "═" * 62 + "╝" + RST)
    print()
    fails = []
    print("  " + B + W + "LEITOR  (get_article)" + RST + "  " + D + "E=eco  N=navbox  L=ext  T=título" + RST)
    print("  " + D + "─" * 64 + RST)
    for aid in IDS:
        p = h["get_article"]({"id": aid})
        t = p.get("title", "")
        txt = reader_text(p.get("html", ""))
        e, n, l, ti = chk_echo(txt, t), chk_nav(txt), chk_ext(txt), chk_title(t)
        if not e:
            fails.append(("leitor", aid, "E"))
        if not n:
            fails.append(("leitor", aid, "N"))
        if not l:
            fails.append(("leitor", aid, "L"))
        if not ti:
            fails.append(("leitor", aid, "T"))
        ok = e and n and l and ti
        lab = (t[:34] + ("…" if len(t) > 34 else "")).ljust(36)
        tail = (D + "selado" + RST) if ok else (Y + "ressalva" + RST)
        print("  " + (G if ok else Y) + "●" + RST + " #" + C + str(aid) + RST + "  " + W + lab + RST + dot(e) + " " + dot(n) + " " + dot(l) + " " + dot(ti) + "  " + tail)
    print()
    print("  " + B + W + "BUSCA  (search · snippet)" + RST + "  " + D + "C=css  T=título" + RST)
    print("  " + D + "─" * 64 + RST)
    for q in QUERIES:
        res = h["search"]({"query": q, "limit": 5}).get("results", [])
        print("  " + M + "❝" + RST + " " + W + q + RST + D + "  (" + str(len(res)) + " hit(s))" + RST)
        for r in res:
            t = r.get("title", "")
            c, ti = chk_css(r.get("snippet", "")), chk_title(t)
            if not c:
                fails.append(("busca", q, "C"))
            if not ti:
                fails.append(("busca", q, "T"))
            ok = c and ti
            print("     " + dot(ok) + "  " + W + (t[:40]).ljust(40) + RST + dot(c) + " " + dot(ti))
    print()
    print(C + "  ╔" + "═" * 62 + "╗" + RST)
    if not fails:
        print(C + "  ║" + RST + B + G + "   ⚖  SELO APOSTO · APRESENTAÇÃO SELADA        " + RST + C + "║" + RST)
        print(C + "  ║" + RST + D + "   eco, navbox, ext, css e título: limpos no payload " + RST + C + "║" + RST)
    else:
        seen, uniq = set(), []
        for f in fails:
            if f not in seen:
                seen.add(f)
                uniq.append(f)
        print(C + "  ║" + RST + B + Y + "   ⚠  " + str(len(uniq)) + " RESSALVA(S) — Hórus aponta:        " + RST + C + "║" + RST)
        for onde, ref, regra in uniq[:8]:
            print(C + "  ║" + RST + Y + "     • " + onde + " #" + str(ref) + "  regra " + regra + RST + C + "║" + RST)
    print(C + "  ╚" + "═" * 62 + "╝" + RST)
    print()
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())