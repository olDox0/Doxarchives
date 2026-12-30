# src/houses/benzaiten_gui/hermes_router.py
# -*- coding: utf-8 -*-
"""
HermesRouter — mensageria JSON bidirecional JS <-> Python (camada Hermes).
==========================================================================
Stdlib-only (json/logging/traceback): embarcá-lo aqui NÃO duplica o Doxoade.

PEGADINHA DA WEBVIEW (por que existe _unwrap):
    A lib webview entrega ao callback de webview_bind os argumentos da
    função JS *embrulhados num array JSON*. Ou seja, quando o frontend faz
        window.__dx_send__('{"action":"stats"}')
    o `req` que chega aqui NÃO é '{"action":"stats"}' — é
        '[{"action":"stats"}]'
    (um array de 1 elemento, porque a JS function recebeu 1 argumento).
    Sem normalizar isso, json.loads devolve uma *lista* e o .get() explode
    em silêncio, matando stats e busca sem derrubar a janela. _unwrap aceita
    os três formatos possíveis (array-embrulhado / dict direto / string de
    dict) para que o contrato de mensagem nunca dependa do embrulho da ponte.
"""
import json
import logging
import sys
import time
import traceback

_log = logging.getLogger("thoth.gui.hermes")


class HermesRouter:
    """
    Uso:
        win = BenzaitenWindow("App", mode="web")
        router = HermesRouter(win)
        router.register_action("search", minha_funcao)   # fn(payload) -> dict
    """

    def __init__(self, window):
        self.window = window
        self._handlers = {}
        self.window.on_message(self._handle_raw_message)
        _log.info("[HERMES] router escutando __dx_send__.")

    def register_action(self, action_name: str, handler):
        self._handlers[action_name] = handler

    # ── normalização do envelope ──────────────────────────────────────────
    @staticmethod
    def _unwrap(msg_str: str) -> dict:
        """
        Devolve o dict de requisição independente de como a ponte o embrulhou.
        Cobre:  '[{"..."}]'  (webview: args como array)   <- o caso real hoje
                '{"..."}'   (dict direto, ou string de dict)
                '[{...}]'   (JS passou objeto sem stringify)
        Falha de parse vira {} — o dispatcher responde 'ação desconhecida'
        em vez de propagar exceção para o callback nativo.
        """
        try:
            parsed = json.loads(msg_str.strip())
        except (ValueError, TypeError):
            return {}
        if isinstance(parsed, dict):
            return parsed
        if isinstance(parsed, list):
            if not parsed:
                return {}
            inner = parsed[0]
            if isinstance(inner, dict):
                return inner                       # JS passou objeto direto
            if isinstance(inner, str):
                try:                               # JS passou string (caso real)
                    inner2 = json.loads(inner)
                    return inner2 if isinstance(inner2, dict) else {}
                except (ValueError, TypeError):
                    return {}
        return {}

    # ── callback cru vindo da DLL ─────────────────────────────────────────
    def _handle_raw_message(self, raw_msg):
        msg_str = (raw_msg if isinstance(raw_msg, str)
                   else raw_msg.decode("utf-8", "ignore")
                   if isinstance(raw_msg, (bytes, bytearray)) else str(raw_msg))
        request = self._unwrap(msg_str)
        if not request:
            print(f"[HERMES] ✗ não decodificável: {msg_str[:120]!r}", file=sys.stderr)
            return

        req_id = request.get("id", "?")
        action = request.get("action")
        payload = request.get("payload", {}) or {}
        t0 = time.perf_counter()
        print(f"[HERMES] → {req_id} {action}", file=sys.stderr)

        if action not in self._handlers:
            print(f"[HERMES] ✗ {req_id} ação NÃO registrada: {action}", file=sys.stderr)
            self._send_response(req_id, "error",
                                {"message": f"ação desconhecida: {action}"})
            return
        try:
            result = self._handlers[action](payload)
            self._send_response(req_id, "success", result or {})
        except Exception as e:
            _log.error("[HERMES] handler '%s' falhou:\n%s", action, traceback.format_exc())
            self._send_response(req_id, "error", {"message": str(e)})
        finally:
            ms = (time.perf_counter() - t0) * 1000
            print(f"[HERMES] ← {req_id} {action} em {ms:.0f}ms", file=sys.stderr)

    def _send_response(self, req_id, status, payload):
        response = {"id": req_id, "status": status, "payload": payload}
        json_str = json.dumps(response, ensure_ascii=False)
        safe = (json_str.replace("\\", "\\\\").replace("'", "\\'")
                .replace("\n", "\\n"))
        self.window.eval_js(f"window.__dx_receive__('{safe}');")
