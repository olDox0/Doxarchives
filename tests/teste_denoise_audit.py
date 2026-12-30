# tests/teste_denoise_audit.py
# -*- coding: utf-8 -*-
"""
Auditoria de corte/trimming contra o banco REAL.
Para cada artigo amostrado, mede o pipeline de denoise etapa por etapa e
mostra O QUE foi cortado, para provar que o corte de rodapé para no marco
certo e não devora prosa do meio.

Saída:
  • terminal  -> resumo por artigo + destaque dos cortes SUSPEITOS
  • arquivo   -> data/forensic/denoise_audit.txt (detalhe completo)

Alertas (Hórus) — qualquer um destes vira "⚠ REVER":
  TAIL  : o corte de rodapé removeu > 40% do artigo (marco apareceu cedo
          demais — template no meio, não no fim).
  PUNCT : o texto útil NÃO termina com pontuação de fim de frase
          (corte no meio de uma frase).
  CSS2  : a 2ª passada (blocos órfãos) comeu > 5% (risco de prosa com {}).
"""
import sys
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from utils.doxcolors import Fore, Style
except Exception:
    class _F:
        def __getattr__(self, n): return ""
    Fore, Style = _F(), type("S", (), {"RESET_ALL": "", "BRIGHT": ""})()
C, G, Y, R, W, D, RST = (Fore.CYAN, Fore.GREEN, Fore.YELLOW, Fore.RED,
                         Fore.WHITE, getattr(Fore, "DIM", ""), Style.RESET_ALL)

# ── importa as funções de denoise do handler (defensivo: fallback = no-op) ──
import src.houses.benzaiten_gui.handlers as H
_fb = []
def _grab(name):
    fn = getattr(H, name, None)
    if fn is None:
        _fb.append(name)
        return lambda *a, **k: a[0]
    return fn
_strip_css_text      = _grab("_strip_css_text")
_strip_css_blocks    = _grab("_strip_css_blocks")
_trim_wiki_tail      = _grab("_trim_wiki_tail")
_strip_leading_title = _grab("_strip_leading_title")
_extract_title       = _grab("_extract_title")

from src.houses.thoth_engine.searcher import NexusSearcher

DB = ROOT / "data" / "thoth_zstd_v8.db"
OUT = ROOT / "data" / "forensic" / "denoise_audit.txt"

# pontuação que indica fim "natural" de trecho (referências [n] fecham com ])
_END_OK = set(".!?;]\"')")


def audit_one(raw: str):
    """Aplica o pipeline na mesma ordem do handler e mede cada etapa."""
    t0 = raw
    t1 = _strip_css_text(t0)
    t2 = _strip_css_blocks(t1)
    t3 = _trim_wiki_tail(t2)            # <- o corte que queremos auditar
    title = _extract_title(t3) or ""
    t4 = _strip_leading_title(t3, title)
    n = len(t0) or 1
    return {
        "raw": len(t0), "css1": len(t1), "css2": len(t2),
        "tail": len(t3), "final": len(t4), "title": title,
        "css1_pct": (len(t0) - len(t1)) / n,
        "css2_pct": (len(t1) - len(t2)) / n,
        "tail_pct": (len(t2) - len(t3)) / n,
        "echo_pct": (len(t3) - len(t4)) / n,
        "total_pct": (len(t0) - len(t4)) / n,
        "tail_blob": t2[len(t3):],      # o que o corte de rodapé jogou fora
        "echo_blob": t3[:len(t3) - len(t4)],
        "end_useful": t4[-220:],
        "t4": t4,
    }


def flags(m):
    """Devolve (lista_de_alertas, ok_bool)."""
    al = []
    if m["tail_pct"] > 0.40:
        al.append("TAIL")
    last = (m["t4"].rstrip()[-1:] or " ")
    if m["final"] > 200 and last not in _END_OK:
        al.append("PUNCT")
    if m["css2_pct"] > 0.05:
        al.append("CSS2")
    return al, not al


def pick_ids(conn):
    """Mistura que estressa os casos: conhecidos + maior + menor + aleatórios."""
    ids, seen = [], set()
    def add(rows):
        for r in rows:
            i = r[0]
            if i not in seen:
                seen.add(i); ids.append(i)
    try:
        add(conn.execute(
            "SELECT a.id FROM articles_fts f JOIN articles a ON a.id=f.rowid "
            "WHERE articles_fts MATCH 'oxidation' ORDER BY f.rank LIMIT 3").fetchall())
    except Exception:
        pass
    add(conn.execute("SELECT id FROM articles ORDER BY raw_size DESC LIMIT 1").fetchall())
    add(conn.execute("SELECT id FROM articles WHERE raw_size>500 "
                     "ORDER BY raw_size ASC LIMIT 1").fetchall())
    add(conn.execute("SELECT id FROM articles ORDER BY RANDOM() LIMIT 3").fetchall())
    return ids


def main():
    if _fb:
        print(f"{Y}⚠ funções ausentes no handlers (usando no-op): {_fb}{RST}")
    if not DB.exists():
        print(f"{R}❌ banco ausente: {DB}{RST}"); return 1

    searcher = NexusSearcher(str(DB))
    conn = searcher.conn
    ids = pick_ids(conn)
    print(f"{C}🔬 AUDITORIA DE CORTE — {len(ids)} artigos do banco real{RST}")
    if _fb:
        print(f"{Y}   (no-op em: {_fb}){RST}")
    print()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    lines = []                      # buffer do arquivo de detalhe
    rows = []                       # métricas p/ resumo
    n_alert = 0

    for aid in ids:
        row = conn.execute(
            "SELECT id, path, title, compressed_content, raw_size "
            "FROM articles WHERE id=?", (aid,)).fetchone()
        if not row:
            continue
        try:
            raw = searcher.dctx.decompress(row["compressed_content"]).decode("utf-8", "ignore")
        except Exception as e:
            print(f"{R}   #{aid}: falha ao descomprimir ({e}){RST}")
            continue
        m = audit_one(raw)
        al, ok = flags(m)
        n_alert += (0 if ok else 1)
        rows.append((aid, m, al))

        tag = f"{G}✔{RST}" if ok else f"{Y}⚠ {','.join(al)}{RST}"
        # ── terminal: bloco compacto ──
        print(f"{C}══ #{aid}{C}  {W}{(m['title'] or row['title'])[:48]}{RST}  "
              f"{D}(raw {m['raw']:,}c){RST}  {tag}")
        print(f"   {D}css-texto {m['css1_pct']*100:4.1f}%  "
              f"blocos {m['css2_pct']*100:4.1f}%  "
              f"rodapé {m['tail_pct']*100:4.1f}%  "
              f"eco {m['echo_pct']*100:3.1f}%  "
              f"=> removido {m['total_pct']*100:5.1f}%{RST}")
        eu = m["end_useful"].replace("\n", " ").strip()
        print(f"   {D}fim útil:{RST} {W}…{eu[-160:]}{RST}")
        if not ok:
            tb = m["tail_blob"].replace("\n", " ").strip()
            print(f"   {Y}↳ cortado no rodapé:{RST} {W}{tb[:300]}{RST}")
        print()

        # ── arquivo: detalhe generoso ──
        lines.append(f"{'='*78}")
        lines.append(f"ARTIGO #{aid}  title_meta={row['title']!r}  "
                     f"title_extraido={m['title']!r}")
        lines.append(f"  path={row['path']}  raw={m['raw']:,}  "
                     f"final={m['final']:,}  removido={m['total_pct']*100:.1f}%")
        lines.append(f"  etapas(chars): raw {m['raw']} -> css1 {m['css1']} -> "
                     f"css2 {m['css2']} -> tail {m['tail']} -> final {m['final']}")
        lines.append(f"  ALERTAS: {al if al else 'nenhum'}")
        lines.append(f"  -- FIM DO TEXTO ÚTIL (últimos 600c) --")
        lines.append(m["t4"][-600:])
        lines.append(f"  -- LIXO CORTADO NO RODAPÉ (primeiros 800c) --")
        lines.append(m["tail_blob"][:800] or "(nada cortado)")
        lines.append("")

    # ── resumo ──
    print(f"{C}{'═'*70}{RST}")
    print(f"{W}📊 RESUMO{RST}   artigos={len(rows)}   "
          f"{G if n_alert == 0 else Y}cortes suspeitos={n_alert}{RST}")
    if rows:
        by_tail = max(rows, key=lambda r: r[1]["tail_pct"])
        by_tot = max(rows, key=lambda r: r[1]["total_pct"])
        print(f"   {D}maior corte de rodapé:{RST} #{by_tail[0]} "
              f"({by_tail[1]['tail_pct']*100:.1f}%)")
        print(f"   {D}maior remoção total  :{RST} #{by_tot[0]} "
              f"({by_tot[1]['total_pct']*100:.1f}%)")
        susp = [r for r in rows if r[2]]
        if susp:
            print(f"   {Y}⚠ REVER (id : motivos):{RST}")
            for aid, m, al in susp:
                print(f"      #{aid}  {al}  "
                      f"rodapé={m['tail_pct']*100:.0f}% "
                      f"css2={m['css2_pct']*100:.0f}% "
                      f"ultimo_char={m['t4'].rstrip()[-1:]!r}")
        else:
            print(f"   {G}✔ nenhum corte passou do limite — conteúdo útil intacto.{RST}")
    print(f"{C}{'═'*70}{RST}")

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n{D}📄 detalhe completo gravado em: {OUT}{RST}")
    print(f"{D}   (abra no editor pra inspecionar o lixo cortado artigo a artigo){RST}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())