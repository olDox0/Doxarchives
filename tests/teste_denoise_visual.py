# tests/teste_denoise_visual.py
# -*- coding: utf-8 -*-
"""
Dossiê visual de denoise — prova com os olhos, não só com números.
==================================================================
Pega um artigo (default: o menor legível do banco; ou --id N) e gera um
HTML de 3 painéis que abre no navegador:

  BRUTO   = o clean_text que o Hades guarda, com os trechos removidos
            marcados como "raio-x" (você vê o buraco que o denoise abre).
  LIMPO   = o resultado final renderizado com o article.css REAL do leitor
            (a aparência exata que o painel direito da GUI teria).
  CORTADO = o lixo, separado por QUAL regra o comeu (CSS-texto / blocos
            órfãos / rodapé / eco do título), cada um com sua cor.

Não reimplementa o denoise: importa as 5 funções do handlers.py (fonte
única). O difflib entra só para DESENHAR a diferença entre as etapas.

Uso:
  python tests/teste_denoise_visual.py                 # menor artigo legível
  python tests/teste_denoise_visual.py --id 7589       # artigo específico
  python tests/teste_denoise_visual.py --max-chars 3000
  python tests/teste_denoise_visual.py --no-open
"""
import sys
import html
import argparse
import difflib
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from utils.doxcolors import Fore, Style
    C, G, Y, R, W, D, RST = (Fore.CYAN, Fore.GREEN, Fore.YELLOW, Fore.RED,
                             Fore.WHITE, getattr(Fore, "DIM", ""), Style.RESET_ALL)
except Exception:
    C = G = Y = R = W = D = RST = ""

# ── importa o denoise REAL do handler (falha claro se faltar) ───────────────
_NEED = ("_strip_css_text", "_strip_css_blocks", "_trim_wiki_tail",
         "_extract_title", "_strip_leading_title")
try:
    from src.houses.benzaiten_gui.handlers import (
        _strip_css_text, _strip_css_blocks, _trim_wiki_tail,
        _trim_wiki_tailnav,                       # ← o teste usa direto no raio-x
        _extract_title, _strip_leading_title,
    )
except Exception as e:
    print(f"{R}❌ não consegui importar o denoise do handlers.py: {e}{RST}")
    print(f"   funções esperadas: {_NEED}")
    sys.exit(1)

FRONT_CSS = ROOT / "src" / "houses" / "benzaiten_gui" / "frontend" / "styles" / "article.css"

# 4 cores = 4 regras (da paleta Doxoade)
RULES = [
    ("css1", "CSS-texto  /* … */",        "#ff6700"),
    ("css2", "Blocos órfãos { }",         "#c81576"),
    ("tail", "Rodapé (licença)",          "#006cff"),
    ("nav",  "Navbox (authority/cat/tpl)","#e8aa00"),   # ← nova
    ("echo", "Eco do título",             "#ce699e"),
]


def esc(s: str) -> str:
    return html.escape(s or "", quote=False)


def deleted_fragments(before: str, after: str):
    """Fragmentos que 'after' perdeu em relação a 'before' (na ordem)."""
    sm = difflib.SequenceMatcher(None, before, after, autojunk=False)
    out = []
    for tag, i1, i2, _j1, _j2 in sm.get_opcodes():
        if tag == "delete":
            out.append(before[i1:i2])
    return out


def raw_with_holes(raw: str, final: str) -> str:
    """BRUTO em HTML: texto normal + <mark class=rm> nos trechos removidos."""
    sm = difflib.SequenceMatcher(None, raw, final, autojunk=False)
    parts = []
    for tag, i1, i2, _j1, _j2 in sm.get_opcodes():
        chunk = esc(raw[i1:i2])
        if tag == "delete":
            parts.append(f'<mark class="rm">{chunk}</mark>')
        else:
            parts.append(chunk)
    return "".join(parts)


def limpo_html(body: str) -> str:
    """Corpo final → parágrafos escapados (o .reader cuida do resto)."""
    safe = esc(body)
    paras = [p for p in safe.split("\n\n") if p.strip()]
    inner = "".join(f"<p>{p.replace(chr(10), '<br>')}</p>" for p in paras) \
        or "<p><em>(vazio)</em></p>"
    return f'<div class="reader">{inner}</div>'


def pick_id(conn, want_id, min_chars, max_chars):
    if want_id:
        row = conn.execute("SELECT id, raw_size, title FROM articles WHERE id=?",
                           (want_id,)).fetchone()
        if not row:
            print(f"{R}❌ id {want_id} não existe no banco.{RST}"); sys.exit(1)
        top = [row]
    else:
        q = ("SELECT id, raw_size, title FROM articles "
             f"WHERE raw_size >= {int(min_chars)} "
             + (f"AND raw_size <= {int(max_chars)} " if max_chars else "")
             + "ORDER BY raw_size ASC LIMIT 8")
        top = conn.execute(q).fetchall()
        if not top:
            print(f"{R}❌ nenhum artigo com raw_size >= {min_chars}.{RST}"); sys.exit(1)
    return top[0]["id"], top


# ── CSS do dossiê (string pura, sem f-string → sem {{ }} hell) ──────────────
DOSSIER_CSS = r"""
:root{
  --bg:#0f0d0f; --panel:#19171a; --panel2:#2f2e30; --border:#4c4552;
  --txt:#d2dce6; --mut:#7c7884; --em:#26bc5f; --em2:#197b3f;
  --blaze:#ff6700; --mag:#c81576; --blue:#006cff; --pink:#ce699e;
  --disp:'Bahnschrift','Segoe UI Variable Display','DIN Alternate',system-ui,sans-serif;
  --body:'Segoe UI Variable Text','Segoe UI',system-ui,sans-serif;
  --mono:'Cascadia Code','Consolas',ui-monospace,monospace;
}
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%}
body{
  font-family:var(--body);color:var(--txt);background:var(--bg);
  background-image:
    radial-gradient(820px 460px at 4% -10%, rgba(38,188,95,.10), transparent 60%),
    radial-gradient(720px 460px at 100% -6%, rgba(0,108,255,.08), transparent 58%),
    radial-gradient(rgba(255,255,255,.022) 1px, transparent 1px);
  background-size:auto,auto,22px 22px;background-attachment:fixed;
  padding:26px 30px 60px;line-height:1.5;-webkit-font-smoothing:antialiased;
}
.masthead{display:flex;align-items:baseline;gap:16px;flex-wrap:wrap;
  border-bottom:1px solid var(--border);padding-bottom:14px;margin-bottom:18px}
.kicker{font-family:var(--mono);font-size:11px;letter-spacing:3px;color:var(--em);
  text-transform:uppercase}
.masthead h1{font-family:var(--disp);font-weight:600;font-size:34px;letter-spacing:.5px}
.masthead .sub{font-family:var(--mono);font-size:13px;color:var(--mut)}
.masthead .sub b{color:var(--txt);font-weight:600}

/* faixa de telemetria (estilo Horus, não cards) */
.tele{display:flex;align-items:center;gap:22px;flex-wrap:wrap;
  background:linear-gradient(90deg,rgba(25,23,26,.9),rgba(25,23,26,.5));
  border:1px solid var(--border);border-radius:10px;padding:12px 18px;margin-bottom:20px}
.metric{display:flex;flex-direction:column;gap:2px}
.metric .v{font-family:var(--disp);font-size:22px;font-weight:600;letter-spacing:.4px}
.metric .v.em{color:var(--em)} .metric .v.blaze{color:var(--blaze)}
.metric .l{font-family:var(--mono);font-size:10px;letter-spacing:1px;color:var(--mut);text-transform:uppercase}
.bars{display:flex;gap:14px;margin-left:auto;flex-wrap:wrap}
.bar{width:120px}
.bar .bl{font-family:var(--mono);font-size:10px;color:var(--mut);display:flex;justify-content:space-between;margin-bottom:3px}
.bar .track{height:6px;background:var(--panel2);border-radius:4px;overflow:hidden}
.bar .fill{height:100%;width:0;border-radius:4px;transition:width .9s cubic-bezier(.2,.7,.2,1)}

/* grid dos 3 painéis */
.grid{display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px}
@media(max-width:1100px){.grid{grid-template-columns:1fr}}
.panel{background:rgba(25,23,26,.62);border:1px solid var(--border);border-radius:12px;
  display:flex;flex-direction:column;overflow:hidden;
  opacity:0;transform:translateY(12px);animation:rise .5s ease forwards}
.panel:nth-child(2){animation-delay:.08s} .panel:nth-child(3){animation-delay:.16s}
@keyframes rise{to{opacity:1;transform:none}}
.phead{display:flex;align-items:center;gap:9px;padding:11px 14px;border-bottom:1px solid var(--border)}
.dot{width:9px;height:9px;border-radius:50%;flex-shrink:0}
.phead .name{font-family:var(--disp);font-size:15px;font-weight:600;letter-spacing:.4px}
.phead .sz{margin-left:auto;font-family:var(--mono);font-size:11px;color:var(--mut)}
.pbody{padding:14px;overflow:auto;max-height:78vh}

/* BRUTO raio-x */
.raw{font-family:var(--mono);font-size:12px;line-height:1.65;white-space:pre-wrap;
  word-break:break-word;color:#b9c2cf}
.raw .rm{background:rgba(255,103,0,.15);border-bottom:1px dotted rgba(255,103,0,.7);
  border-radius:2px;color:#e7c3ad;transition:background .15s}
.raw .rm:hover{background:rgba(255,103,0,.34)}
.raw.holes-off .rm{background:transparent;border-bottom:none;color:#6b7280}
.raw-toggle{font-family:var(--mono);font-size:10px;color:var(--mut);cursor:pointer;
  border:1px solid var(--border);border-radius:5px;padding:2px 8px;background:transparent}
.raw-toggle:hover{color:var(--em);border-color:var(--em)}

/* CORTADO */
.rule{margin-bottom:14px}
.rule-h{font-family:var(--mono);font-size:11px;letter-spacing:.5px;display:flex;
  align-items:center;gap:7px;margin-bottom:6px}
.rule-h .sw{width:10px;height:10px;border-radius:2px}
.rule-h .n{color:var(--mut)}
.frag{display:block;font-family:var(--mono);font-size:11px;line-height:1.5;
  white-space:pre-wrap;word-break:break-word;padding:6px 9px;margin:4px 0;
  border-left:3px solid var(--rc,#444);background:rgba(255,255,255,.025);
  border-radius:0 5px 5px 0;color:#9aa3af;transition:transform .12s,box-shadow .12s}
.frag:hover{transform:translateX(2px);box-shadow:-3px 0 0 0 var(--rc)}
.frag.hot{outline:1px solid var(--rc);background:rgba(255,255,255,.06)}
.empty-rule{font-family:var(--mono);font-size:11px;color:#54596a;font-style:italic;padding:4px 9px}

.foot{margin-top:22px;font-family:var(--mono);font-size:11px;color:var(--mut);
  border-top:1px solid var(--border);padding-top:12px;display:flex;gap:18px;flex-wrap:wrap}
.foot b{color:var(--txt);font-weight:600}
"""

DOSSIER_JS = r"""
(function(){
  // medidores enchem no load
  requestAnimationFrame(function(){
    document.querySelectorAll('.fill').forEach(function(f){
      f.style.width = (f.dataset.pct || 0) + '%';
    });
  });
  // toggle raio-x no bruto
  var tgl = document.getElementById('rawToggle');
  var raw = document.getElementById('rawBody');
  if(tgl && raw){
    tgl.addEventListener('click', function(){
      raw.classList.toggle('holes-off');
      tgl.textContent = raw.classList.contains('holes-off') ? 'mostrar cortes' : 'ocultar cortes';
    });
  }
  // hover no fragmento -> realça 1ª ocorrência no bruto (best effort)
  var marks = raw ? Array.prototype.slice.call(raw.querySelectorAll('.rm')) : [];
  document.querySelectorAll('.frag').forEach(function(fr){
    fr.addEventListener('mouseenter', function(){
      var needle = (fr.dataset.txt || '').slice(0,40);
      if(!needle) return;
      marks.forEach(function(m){
        if(m.textContent.indexOf(needle) === 0 || m.textContent.slice(0,40) === needle){
          m.classList.add('hot');
        }
      });
    });
    fr.addEventListener('mouseleave', function(){
      marks.forEach(function(m){ m.classList.remove('hot'); });
    });
  });
})();
"""


def build_html(aid, title, raw, final, frags_by_rule, raw_holes, limpo,
               article_css, sizes, pcts, top):
    # barras de telemetria
    bars = ""
    for key, _label, color in RULES:
        bars += (f'<div class="bar"><div class="bl"><span style="color:{color}">'
                 f'{_label.split()[0]}</span><span>{pcts[key]:.0f}%</span></div>'
                 f'<div class="track"><div class="fill" data-pct="{min(pcts[key],100):.0f}" '
                 f'style="background:{color}"></div></div></div>')

    # painel CORTADO
    cort = ""
    for key, label, color in RULES:
        frags = frags_by_rule.get(key, [])
        cort += f'<div class="rule"><div class="rule-h"><span class="sw" style="background:{color}"></span>' \
                f'<span style="color:{color}">{esc(label)}</span>' \
                f'<span class="n">· {len(frags)} trecho(s)</span></div>'
        if frags:
            for fr in frags:
                show = fr if len(fr) <= 600 else fr[:600] + " …"
                cort += (f'<code class="frag" style="--rc:{color}" '
                         f'data-txt="{esc(fr[:40])}">{esc(show)}</code>')
        else:
            cort += '<div class="empty-rule">— nada removido por esta regra —</div>'
        cort += '</div>'

    # lista de ids pra ele trocar fácil
    top_html = " · ".join(f'#{r["id"]}' for r in top)

    # article.css sem o body{background} (senão pinta o painel)
    acss = article_css.replace("html,body{margin:0;background:#16131b}", "") \
                      .replace("html, body { margin: 0; background: #16131b; }", "")

    body = f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Dossiê Denoise · #{aid}</title>
<style>{DOSSIER_CSS}</style>
<style>{acss}</style>
</head><body>
  <div class="masthead">
    <div>
      <div class="kicker">Thotharchive · auditoria visual de denoise</div>
      <h1>{esc(title or f'Article_{aid}')}</h1>
    </div>
    <div class="sub">REF <b>#{aid}</b> · amostra: {top_html}</div>
  </div>

  <div class="tele">
    <div class="metric"><span class="v">{sizes['raw']:,}</span><span class="l">bruto (chars)</span></div>
    <div class="metric"><span class="v em">{sizes['final']:,}</span><span class="l">limpo</span></div>
    <div class="metric"><span class="v blaze">{sizes['removed']:,}</span><span class="l">removido</span></div>
    <div class="metric"><span class="v">{pcts['total']:.0f}%</span><span class="l">redução</span></div>
    <div class="bars">{bars}</div>
  </div>

  <div class="grid">
    <section class="panel">
      <div class="phead"><span class="dot" style="background:var(--blaze)"></span>
        <span class="name">BRUTO · raio-x</span>
        <button class="raw-toggle" id="rawToggle">ocultar cortes</button></div>
      <div class="pbody"><pre class="raw" id="rawBody">{raw_holes}</pre></div>
    </section>
    <section class="panel">
      <div class="phead"><span class="dot" style="background:var(--em)"></span>
        <span class="name">LIMPO · leitor</span>
        <span class="sz">{sizes['final']:,} c</span></div>
      <div class="pbody">{limpo}</div>
    </section>
    <section class="panel">
      <div class="phead"><span class="dot" style="background:var(--blue)"></span>
        <span class="name">CORTADO · por regra</span>
        <span class="sz">{sizes['removed']:,} c</span></div>
      <div class="pbody">{cort}</div>
    </section>
  </div>

  <div class="foot">
    <span>gerado por <b>tests/teste_denoise_visual.py</b></span>
    <span>bruto→limpo via difflib (desenho) · denoise via <b>handlers.py</b> (lógica)</span>
    <span>hover num trecho cortado → realça no BRUTO</span>
  </div>

<script>{DOSSIER_JS}</script>
</body></html>"""
    return body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", type=int, default=None)
    ap.add_argument("--min-chars", type=int, default=300)
    ap.add_argument("--max-chars", type=int, default=None)
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()

    from src.houses.thoth_engine.searcher import NexusSearcher
    db = ROOT / "data" / "thoth_zstd_v8.db"
    if not db.exists():
        print(f"{R}❌ banco ausente: {db}{RST}"); return 1
    s = NexusSearcher(str(db))
    conn = s.conn

    aid, top = pick_id(conn, a.id, a.min_chars, a.max_chars)
    row = conn.execute("SELECT title, compressed_content, raw_size FROM articles WHERE id=?",
                       (aid,)).fetchone()
    raw = s.dctx.decompress(row["compressed_content"]).decode("utf-8", "ignore")

    if len(raw) > 60000:
        print(f"{Y}⚠ artigo grande ({len(raw):,}c) — o difflib pode demorar alguns segundos.{RST}")

    # pipeline instrumentado (mesma ordem do handler)
    after_css1 = _strip_css_text(raw)
    after_css2 = _strip_css_blocks(after_css1)
    after_tail = _trim_wiki_tail(after_css2)
    after_nav  = _trim_wiki_tailnav(after_tail)                       # ← nova
    title = _extract_title(after_nav) or row["title"] or f"Article_{aid}"
    final = _strip_leading_title(after_nav, title)

    frags_by_rule = {
        "css1": deleted_fragments(raw, after_css1),
        "css2": deleted_fragments(after_css1, after_css2),
        "tail": deleted_fragments(after_css2, after_tail),
        "nav":  deleted_fragments(after_tail, after_nav),             # ← nova
        "echo": deleted_fragments(after_nav, final),
    }
    sizes = {"raw": len(raw), "final": len(final), "removed": len(raw) - len(final)}
    n = len(raw) or 1
    pcts = {k: sum(len(x) for x in frags_by_rule[k]) / n * 100 for k in frags_by_rule}
    pcts["total"] = sizes["removed"] / n * 100

    article_css = FRONT_CSS.read_text(encoding="utf-8") if FRONT_CSS.exists() else \
        ".reader{font-family:sans-serif;color:#d6dce6;line-height:1.7}"

    raw_holes = raw_with_holes(raw, final)
    limpo = limpo_html(final)

    out_dir = ROOT / "data" / "forensic"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"denoise_visual_{aid}.html"
    out.write_text(build_html(aid, title, raw, final, frags_by_rule, raw_holes, limpo,
                              article_css, sizes, pcts, top), encoding="utf-8")

    # ── terminal ──
    print(f"\n{C}{'═' * 70}{RST}")
    print(f"{W}🔬 DOSSIÊ VISUAL DE DENOISE{RST}")
    print(f"{C}{'═' * 70}{RST}")
    print(f"   {D}id      :{RST} {W}#{aid}{RST}   {D}título:{RST} {W}{(title or '')[:52]}{RST}")
    print(f"   {D}bruto   :{RST} {sizes['raw']:>8,} c   "
          f"{D}limpo:{RST} {G}{sizes['final']:>8,} c{RST}   "
          f"{D}removido:{RST} {Y}{sizes['removed']:>7,} c ({pcts['total']:.0f}%){RST}")
    for key, label, color in RULES:
        nf = len(frags_by_rule[key])
        print(f"      {D}•{RST} {label:<22} {pcts[key]:>5.1f}%  {D}({nf} trecho(s)){RST}")
    print(f"\n   {D}menores disponíveis (--id N para trocar):{RST}")
    print(f"      {W}" + "  ".join(f'#{r["id"]}({r["raw_size"]:,}c)' for r in top) + f"{RST}")
    print(f"\n   {G}📄{RST} {out}")
    if not a.no_open:
        print(f"   {C}🌐 abrindo no navegador…{RST}")
        try:
            webbrowser.open(f"file:///{out.resolve()}")
        except Exception as e:
            print(f"   {Y}⚠ não abriu automaticamente: {e}{RST}")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())