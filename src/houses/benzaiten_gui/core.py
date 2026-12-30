# src/houses/benzaiten_gui/core.py
# -*- coding: utf-8 -*-
"""
BENZAITEN CORE — camada Python sobre a dxgui.dll (webview edition).
====================================================================
Estratégia de dependência: LOCALIZAR, não duplicar.
----------------------------------------------------
Este módulo NÃO importa o Doxoade. Ele *localiza* a dxgui.dll (e, no
Windows, o WebView2Loader.dll que vive ao lado) onde o Doxoade já os
forjou, e os referencia in-place. Consequências:

  • zero bytes de binário copiados para o Thotharchive;
  • zero `pip install -e doxoade` (não puxa o monstro inteiro);
  • zero PYTHONPATH global;
  • o WebView2 runtime continua vindo do SO (decisão soberana anterior).

Ordem de localização da pasta `benzaiten/` (barata, cacheada, 1× no import):
  1. $THOTH_DXGUI_DIR  / $DOXOADE_ROOT  — override explícito (CI, layout exótico)
  2. <pacote>/native/                   — vendorizado (distribuição 100% offline)
  3. <raiz_thoth>/.doxoade/benzaiten/   — se o Thotharchive vier a forjar a sua
  4. busca rasa de um Doxoade irmão     — varre 2 níveis a partir de ancestrais
                                          (cobre Projetos_…/Projeto OADE/doxoade
                                          sem hardcodar o nome da pasta-pai)

A API é idêntica à do core original do Doxoade, então thoth_window.py e
hermes_router.py funcionam sem alteração de contrato.
"""
import ctypes
import logging
import os
import sys
from pathlib import Path

_log = logging.getLogger("thoth.gui.benzaiten")

_DLL_NAME = "dxgui.dll" if sys.platform == "win32" else "libdxgui.so"
_HERE = Path(__file__).resolve().parent
# .../benzaiten_gui/core.py -> parents[3] == raiz do Thotharchive
_THOTH_ROOT = _HERE.parents[3]

# Preenchido uma vez por _locate_benzaiten_dir(); exposto para o banner.
DXGUI_ORIGIN: str = ""


def _iter_benzaiten_dirs_under(anchor: Path, depth: int = 2):
    """
    Gera candidatos <…>/doxoade/.doxoade/benzaiten e <…>/.doxoade/benzaiten
    descendo até `depth` níveis via iterdir (dirs only). Busca RASA e barata:
    em layouts reais são dezenas de stat, nunca uma varredura de disco.
    """
    # a própria âncora pode ser o Doxoade, ou conter .doxoade/benzaiten
    for direct in (anchor / ".doxoade" / "benzaiten",
                   anchor / "doxoade" / ".doxoade" / "benzaiten"):
        yield direct

    frontier = [anchor]
    for _ in range(depth):
        nxt = []
        for d in frontier:
            try:
                children = [c for c in d.iterdir() if c.is_dir()]
            except OSError:
                continue
            for c in children:
                yield c / ".doxoade" / "benzaiten"          # c == doxoade
                yield c / "doxoade" / ".doxoade" / "benzaiten"
                nxt.append(c)
        frontier = nxt


def _locate_benzaiten_dir() -> Path:
    """Resolve a pasta que contém dxgui.dll (+ WebView2Loader.dll)."""
    global DXGUI_ORIGIN
    want = _DLL_NAME

    # 1) overrides explícitos
    for env in ("THOTH_DXGUI_DIR", "DOXOADE_ROOT"):
        v = os.environ.get(env)
        if not v:
            continue
        base = Path(v).expanduser()
        cand = base if (base / want).exists() else (base / ".doxoade" / "benzaiten")
        if (cand / want).exists():
            DXGUI_ORIGIN = f"env:{env}"
            return cand

    # 2) vendorizado dentro do pacote
    for cand in (_HERE / "native", _HERE):
        if (cand / want).exists():
            DXGUI_ORIGIN = "vendorizado"
            return cand

    # 3) raiz do Thotharchive (se vier a forjar a sua própria)
    own = _THOTH_ROOT / ".doxoade" / "benzaiten"
    if (own / want).exists():
        DXGUI_ORIGIN = "thoth-local"
        return own

    # 4) Doxoade irmão — sobe até 3 ancestrais e varre raso
    seen = set()
    anchor = _THOTH_ROOT
    for _ in range(4):
        for cand in _iter_benzaiten_dirs_under(anchor, depth=2):
            key = str(cand)
            if key in seen:
                continue
            seen.add(key)
            if (cand / want).exists():
                DXGUI_ORIGIN = f"localizado ({anchor.name})"
                return cand
        parent = anchor.parent
        if parent == anchor:
            break
        anchor = parent

    raise FileNotFoundError(
        "dxgui.dll não localizada. O Thotharchive referencia o Benzaiten do "
        "Doxoade in-place (sem copiar, sem instalar). Tentativas esgotadas.\n"
        "   saídas econômicas (escolha UMA):\n"
        "     a) setar DOXOADE_ROOT=<raiz do Doxoade> no ambiente, ou\n"
        "     b) copiar dxgui.dll + WebView2Loader.dll para "
        f"{_HERE / 'native'}\n"
        "   (o WebView2 em si NÃO é copiado — vem do sistema operacional)."
    )


def _load_native_lib() -> ctypes.CDLL:
    bin_dir = _locate_benzaiten_dir()
    lib_path = bin_dir / _DLL_NAME
    if sys.platform == "win32":
        # add_dll_directory faz o Windows achar o WebView2Loader.dll ao lado,
        # sem precisar copiar nada para o Thotharchive.
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(str(bin_dir))
            except OSError as e:
                _log.debug("add_dll_directory falhou (seguindo): %s", e)
    _log.info("[BENZAITEN] dll <- %s  [%s]", lib_path, DXGUI_ORIGIN)
    return ctypes.CDLL(str(lib_path))


# ── bindings ctypes (idênticos ao core original) ────────────────────────────
CLICK_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_int)
READY_CALLBACK = ctypes.CFUNCTYPE(None)
MSG_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_char_p)

_dxlib = _load_native_lib()


def _bind(name, argtypes, restype):
    try:
        fn = getattr(_dxlib, name)
        fn.argtypes = argtypes
        fn.restype = restype
        return fn
    except AttributeError:
        return None


_fn_create = _bind("dxgui_create_window",
                   [ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_int],
                   ctypes.c_void_p)
_fn_run = _bind("dxgui_run_loop", [], None)
_fn_is_rdy = _bind("dxgui_is_ready", [], ctypes.c_int)
_fn_click = _bind("dxgui_set_click_callback", [CLICK_CALLBACK], None)
_fn_nav = _bind("dxgui_navigate", [ctypes.c_void_p, ctypes.c_char_p], None)
_fn_html = _bind("dxgui_load_html", [ctypes.c_void_p, ctypes.c_char_p], None)
_fn_eval = _bind("dxgui_eval_js", [ctypes.c_void_p, ctypes.c_char_p], None)
_fn_ready = _bind("dxgui_set_ready_callback", [READY_CALLBACK], None)
_fn_msg = _bind("dxgui_set_msg_callback", [MSG_CALLBACK], None)

_WEB_SYMBOLS = {"dxgui_navigate": _fn_nav, "dxgui_load_html": _fn_html,
                "dxgui_eval_js": _fn_eval, "dxgui_set_ready_callback": _fn_ready,
                "dxgui_set_msg_callback": _fn_msg}
_missing = [k for k, v in _WEB_SYMBOLS.items() if v is None]
if _missing:
    import warnings
    warnings.warn(
        f"[BENZAITEN] DLL antiga — símbolos ausentes: {_missing}. "
        "Modo 'web' indisponível. Reforje no Doxoade: doxoade gui build",
        stacklevel=1,
    )


def _require_web(fn_ref, fname: str):
    if fn_ref is None:
        raise RuntimeError(
            f"[BENZAITEN] '{fname}' indisponível — DLL antiga. "
            "Rode 'doxoade gui build' no Doxoade e re-localize."
        )


class BenzaitenWindow:
    """Janela Benzaiten. mode='native' (GDI) | 'web' (WebView2/Chromium)."""

    def __init__(self, title: str = "Benzaiten GUI",
                 width: int = 800, height: int = 600,
                 mode: str = "native"):
        self.mode = mode
        self._hwnd = None
        self._ready_cb_ref = None
        self._click_cb_ref = None
        self._msg_cb_ref = None
        self._on_ready_fn = None
        self._on_message_fn = None

        if mode == "web":
            _require_web(_fn_create, "dxgui_create_window")
            c_web = 1
            hwnd = _fn_create(title.encode("utf-8"), width, height, c_web)
            if not hwnd:
                raise RuntimeError("Falha ao criar janela Benzaiten.")
            self._hwnd = hwnd

    # ── registradores ───────────────────────────────────────────────────
    def on_ready(self, fn):
        self._on_ready_fn = fn
        return fn

    def on_message(self, fn):
        self._on_message_fn = fn
        return fn

    def on_click(self, fn):
        if self.mode == "web":
            _log.warning("[BENZAITEN] on_click ignorado no modo 'web'.")
            return fn
        cb = CLICK_CALLBACK(fn)
        self._click_cb_ref = cb
        _fn_click(cb)
        return fn

    # ── ações (só dentro de on_ready no modo web) ───────────────────────
    def navigate(self, url: str):
        _require_web(_fn_nav, "dxgui_navigate")
        _fn_nav(self._hwnd, url.encode("utf-8"))

    def load_html(self, html: str):
        _require_web(_fn_html, "dxgui_load_html")
        _fn_html(self._hwnd, html.encode("utf-8"))

    def eval_js(self, js: str):
        _require_web(_fn_eval, "dxgui_eval_js")
        _fn_eval(self._hwnd, js.encode("utf-8"))

    # ── loop ────────────────────────────────────────────────────────────
    def run(self):
        if self.mode == "web":
            if self._on_ready_fn and _fn_ready:
                cb = READY_CALLBACK(self._on_ready_fn)
                self._ready_cb_ref = cb
                _fn_ready(cb)
            if self._on_message_fn and _fn_msg:
                fn = self._on_message_fn

                def _msg_wrapper(raw: bytes):
                    # Ma'at: NUNCA engolir exceção em silêncio aqui —
                    # este `pass` foi o que enterrou bugs por horas antes.
                    try:
                        fn(raw.decode("utf-8") if raw else "")
                    except Exception as e:
                        _log.error("[BENZAITEN] falha no callback de "
                                   "mensagem: %r", e)

                cb2 = MSG_CALLBACK(_msg_wrapper)
                self._msg_cb_ref = cb2
                _fn_msg(cb2)
            _fn_run()
        else:
            _fn_run()

    @property
    def is_ready(self) -> bool:
        return bool(_fn_is_rdy and _fn_is_rdy())