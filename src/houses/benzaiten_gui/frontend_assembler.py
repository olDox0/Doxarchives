# src/houses/benzaiten_gui/frontend_assembler.py
# -*- coding: utf-8 -*-
"""
FrontendAssembler — Monta o HTML final a partir de parciais, CSS e JS.
======================================================================
O Benzaiten serve o HTML via load_html (sem origem HTTP). Nesse modo,
<link href> e fetch() de arquivos locais morrem por CORS/origem nula.
Manter CSS/JS/parciais SEPARADOS no disco preserva a manutenção; o
assembler faz o "bundle" no momento da carga. É um build-step de uma linha.

Marcadores (comentários HTML, para não quebrar o preview em editor):
    <!-- @include <rel> -->   injeta o conteúdo do parcial (recursivo)
    <!-- @css     <rel> -->   embute o CSS como <style data-embed>
    <!-- @js      <rel> -->   embute o JS  como <script data-embed>

Caminhos sempre relativos a frontend/. @include é recursivo com proteção
de ciclo (stack por nível, com backtrack).

Uso standalone (gera um preview abrível no browser, sem Benzaiten):
    python -m src.houses.benzaiten_gui.frontend_assembler
"""
import re
import webbrowser
from pathlib import Path

_MARKER = re.compile(r'<!--\s*@(include|css|js)\s+([^\s>]+)\s*-->')
_GUARD_HEAD = (
    "<script>/* TYPHON GUARD: olhos no boot do frontend */"
    "window.__ce=[];"
    "window.addEventListener('error',function(e){try{"
    "var p={msg:String(e.message),line:e.lineno,col:e.colno};"
    "if(window.dx_send){dx_send('client_error',p);}"
    "else{window.__ce.push(p.msg+' L'+p.line);}"
    "}catch(_){}});"
    "window.addEventListener('unhandledrejection',function(e){try{"
    "if(window.dx_send){dx_send('client_error',{msg:'rejection: '+((e.reason&&e.reason.message)||e.reason)});}"
    "}catch(_){}});"
    "</script>"
)
_FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"


class FrontendAssembler:
    def __init__(self, frontend_dir: Path = _FRONTEND_DIR):
        self.root = Path(frontend_dir).resolve()

    # ── público ────────────────────────────────────────────────────────
    def compose(self, layout: str = "layout.html", out: Path = None) -> str:
        """Retorna o HTML final. Se `out` for dado, grava o arquivo também."""
        html = self._expand(self.root / layout, stack=set())
        html = re.sub(r"<head[^>]*>", lambda m: m.group(0) + _GUARD_HEAD, html, count=1)
        if out is not None:
            out = Path(out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(html, encoding="utf-8")
        return html

    def read_style(self, relpath: str) -> str:
        """Lê um CSS cru do disco (o handler usa para o iframe do leitor)."""
        return self._read(self.root / relpath)

    # ── interno ────────────────────────────────────────────────────────
    def _expand(self, abs_path: Path, stack: set) -> str:
        key = str(abs_path)
        if key in stack:
            return f"<!-- @include CYCLE BLOCKED: {abs_path.name} -->"
        stack = stack | {key}                       # cópia por nível (backtrack)
        text = self._read(abs_path)

        def repl(m: re.Match) -> str:
            kind, rel = m.group(1), m.group(2)
            target = (self.root / rel).resolve()
            if kind == "include":
                return self._expand(target, stack)
            body = self._read(target)
            if kind == "css":
                return f'<style data-embed="{rel}">\n{body}\n</style>'
            tag = '<script data-embed="%s">' % rel
            start = 'try{if(window.dx_send)dx_send("js_stage",{file:"%s",phase:"start"});}catch(_){}' % rel
            ok = ('try{window.__js_ok=window.__js_ok||{};window.__js_ok["%s"]=1;'
                  'if(window.dx_send)dx_send("js_stage",{file:"%s",phase:"ok"});'
                  'if(window.__ce&&window.__ce.length){dx_send("client_error",{msg:window.__ce.join(" | ")});window.__ce=[];}'
                  '}catch(_){}') % (rel, rel)
            return tag + start + "\n" + body + "\n" + ok + "</script>"

        return _MARKER.sub(repl, text)

    def _read(self, abs_path: Path) -> str:
        if not abs_path.exists():
            raise FileNotFoundError(f"[assembler] não encontrado: {abs_path}")
        return abs_path.read_text(encoding="utf-8")


if __name__ == "__main__":
    asm = FrontendAssembler()
    preview = asm.root / "_preview.html"
    asm.compose(out=preview)
    print(f"[assembler] preview gerado: {preview}")
    try:
        webbrowser.open(preview.as_uri())
    except Exception:
        print("[assembler] abra o arquivo manualmente no browser.")