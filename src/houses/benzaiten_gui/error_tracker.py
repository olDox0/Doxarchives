# src/houses/benzaiten_gui/error_tracker.py
# -*- coding: utf-8 -*-
"""
ErrorTracker — Aparato de diagnóstico e rastreamento de erros (Horus).
======================================================================
Resolve o buraco de observabilidade: erros engolidos por
`except -> return notice` que deixavam o terminal cego e o toast inútil.

3 canais simultâneos (Ma'at: nenhum deles pode derrubar o app):
  1) stderr              -> tempo real (logger pai 'thoth.gui' no StreamHandler)
  2) data/logs/*.log     -> post-mortem (append, thread-safe, à prova de falha)
  3) envelope pro frontend -> toast com a MENSAGEM real, não só a classe

Regra de ouro: log_error()/fail() NUNCA levantam exceção. Observabilidade
não pode virar fonte de crash (o _append_file é blindado; o resto é str/log).
"""
import logging
import sys
import time
import traceback
import threading
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_PROJECT_ROOT = _HERE.parents[2]
_LOG_DIR = _PROJECT_ROOT / "data" / "logs"
_LOG_FILE = _LOG_DIR / "thoth_errors.log"

_lock = threading.Lock()

# ── 1) stderr: configura o logger PAI 'thoth.gui' uma única vez ───────────────
# Como 'thoth.gui.hermes' e 'thoth.gui.handlers' são filhos, eles herdam este
# handler por propagate=True. Isso faz os _log.error() do router APARECEREM no
# terminal de graça (cobre o Nível A sem editar o router).
_PARENT = logging.getLogger("thoth.gui")
if not any(getattr(h, "_thoth_stderr", False) for h in _PARENT.handlers):
    _PARENT.setLevel(logging.DEBUG)
    _sh = logging.StreamHandler(sys.stderr)
    _sh._thoth_stderr = True  # marker p/ idempotência
    _sh.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    _PARENT.addHandler(_sh)

_log = logging.getLogger("thoth.gui.errors")


def _safe(payload, limit=500) -> str:
    """repr truncado do payload (nunca logar BLOBs/HTML gigantes)."""
    try:
        s = repr(payload)
    except Exception:
        s = "<payload não representável>"
    return s if len(s) <= limit else s[:limit] + f"…(+{len(s) - limit}c)"


def _append_file(block: str) -> None:
    """Append no log de post-mortem. Blindado: falha de I/O é ignorada."""
    try:
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
        with _lock:
            with open(_LOG_FILE, "a", encoding="utf-8") as f:
                f.write(block + "\n")
    except Exception:
        pass  # o tracker NUNCA pode derrubar o app


def log_error(action: str, payload, exc: BaseException, *, hint: str = "") -> None:
    """
    Registra um erro nos canais 1 (stderr) e 2 (arquivo).
    DEVE ser chamado DENTRO de um except (usa traceback.format_exc()).
    Não retorna nada — use fail() quando precisar também do envelope pro frontend.
    """
    cls = type(exc).__name__
    msg = str(exc) or cls
    tb = traceback.format_exc()
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    # 1) stderr (tempo real) — traceback completo
    _log.error("🔥 [%s] %s: %s%s\n%s",
               action, cls, msg,
               f" | hint={hint}" if hint else "", tb)
    # 2) arquivo (post-mortem)
    _append_file(
        f"[{ts}] action={action} | {cls}: {msg}\n"
        f"    payload={_safe(payload)} | hint={hint}\n{tb}"
        + "-" * 64
    )


def fail(action: str, payload, exc: BaseException, *, hint: str = "") -> dict:
    """
    log_error() + envelope pro frontend (canal 3).
    O notice carrega a MENSAGEM real (str(exc)), então o toast deixa de ser inútil.
    Retorna dict pronto para o handler devolver: {notice, results, error}.
    """
    log_error(action, payload, exc, hint=hint)
    cls = type(exc).__name__
    msg = str(exc) or cls
    return {
        "notice": f"Erro em {action}: {msg}",   # <- toast agora mostra a causa real
        "results": [],
        "error": {"cls": cls, "msg": msg, "hint": hint},
    }