# tests/teste_handlers.py
# -*- coding: utf-8 -*-
"""
Teste de contrato dos handlers (caixa preta, sem GUI).
Prova que o cérebro devolve EXATAMENTE o que o ui.js consome.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.houses.benzaiten_gui.handlers import make_handlers

try:
    from utils.doxcolors import Fore, Style
except Exception:
    class _F:
        def __getattr__(self, n): return ""
    Fore, Style = _F(), type("S", (), {"RESET_ALL": "", "BRIGHT": ""})()

C, G, Y, R, W, D, RST = (Fore.CYAN, Fore.GREEN, Fore.YELLOW, Fore.RED,
                         Fore.WHITE, getattr(Fore, "DIM", ""), Style.RESET_ALL)
DB = ROOT / "data" / "thoth_zstd_v8.db"


def line(t): print(f"{C}{'─' * 72}{RST}"); print(f"{W}{t}{RST}"); print(f"{C}{'─' * 72}{RST}")


def check(ok, msg):
    print(f"   {G if ok else R}{'✔' if ok else '✘'} {msg}{RST}")
    return ok


def main():
    line("🧠 TESTE DE CONTRATO — handlers do Thotharchive")
    print(f"   {D}banco: {DB.name} ({'presente' if DB.exists() else 'AUSENTE'}){RST}\n")

    h = make_handlers(str(DB))
    ok_all = True

    # 1) stats ─────────────────────────────────────────────────────────────
    line("1️⃣  stats()")
    s = h["stats"]({})
    print(f"   count  = {s.get('count')}")
    print(f"   raw_mb = {s.get('raw_mb', 0):.1f}")
    if s.get("notice"): print(f"   {Y}notice: {s['notice']}{RST}")
    ok_all &= check(isinstance(s.get("count"), int), "retorna {count:int, raw_mb:float}")

    # 2) search ────────────────────────────────────────────────────────────
    line("2️⃣  search('oxidation')")
    res = h["search"]({"query": "oxidation", "limit": 5})
    results = res.get("results", [])
    print(f"   {len(results)} resultado(s){ '  ·  notice: ' + res['notice'] if res.get('notice') else ''}")
    first_id = None
    for r in results[:3]:
        first_id = first_id or r["id"]
        snip = (r.get("snippet") or "")[:90].replace("\n", " ")
        print(f"   {G}■{RST} {W}{r['title']}{RST} {D}[{r['id']} · {r.get('raw_size',0)//1024}KB]{RST}")
        print(f"     {D}{snip}…{RST}")
    ok_all &= check(bool(results), "lista não-vazia")
    ok_all &= check(all({"id", "title", "path", "raw_size", "snippet"} <= set(r) for r in results),
                    "cada item tem {id,title,path,raw_size,snippet}")
    ok_all &= check(all("<" not in (r.get("snippet") or "") for r in results),
                    "snippets sem tags HTML")

    # busca vazia -> [] (o ui.js mostra o empty state)
    empty = h["search"]({"query": "", "limit": 5}).get("results")
    ok_all &= check(empty == [], "query vazia -> results == []")

    # 3) get_article ───────────────────────────────────────────────────────
    line(f"3️⃣  get_article({first_id or 'demo'})")
    aid = first_id or 8335
    art = h["get_article"]({"id": aid})
    html = art.get("html", "")
    print(f"   title    = {W}{art.get('title')}{RST}")
    print(f"   raw_size = {art.get('raw_size')} bytes")
    print(f"   html     = {len(html)} chars")
    print(f"   {D}head: {html[:64].replace(chr(10),' ')}…{RST}")
    ok_all &= check(html.lstrip().lower().startswith("<!doctype"),
                    "html é doc completo (começa com <!doctype)")
    ok_all &= check("class=\"reader\"" in html, "embrulho .reader presente (article.css)")
    ok_all &= check({"id", "title", "path", "raw_size", "html"} <= set(art),
                    "retorna {id,title,path,raw_size,html}")

    # 4) modo demo (banco inexistente) ─────────────────────────────────────
    line("4️⃣  modo demo (banco inexistente)")
    hd = make_handlers(str(ROOT / "data" / "nao_existe.db"))
    sd = hd["stats"]({})
    rd = hd["search"]({"query": "oxide", "limit": 3})
    print(f"   stats.count = {sd.get('count')}  ·  search = {len(rd.get('results',[]))} item(s)")
    if sd.get("notice"): print(f"   {Y}notice: {sd['notice']}{RST}")
    ok_all &= check(bool(sd.get("notice") and rd.get("results")),
                    "sem banco -> notice + dataset demo (GUI sempre abre)")

    # veredicto ────────────────────────────────────────────────────────────
    print()
    line("⚖️  VEREDICTO")
    if ok_all:
        print(f"   {G}🏆 CONTRATO VALIDADO — o ui.js vai consumir tudo sem surpresa.{RST}")
        print(f"   {D}Próximo passo: thoth_window.py + `thotharch gui` (camada 4).{RST}")
    else:
        print(f"   {R}✘ Alguma checagem falhou — revisar acima.{RST}")
    print()
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())