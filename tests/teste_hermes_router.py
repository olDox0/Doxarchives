# tests/teste_hermes_router.py
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.houses.benzaiten_gui.hermes_router import HermesRouter

class _FakeWin:                       # dublê mínimo da BenzaitenWindow
    def __init__(self): self.sent = []; self._cb = None
    def on_message(self, fn): self._cb = fn
    def eval_js(self, js): self.sent.append(js)

win = _FakeWin()
r = HermesRouter(win)
r.register_action("ping", lambda p: {"pong": p.get("msg")})

# o formato EXATO que a webview entrega hoje: array-embrulhado
envelope = '["' + json.dumps({"id": "r1", "action": "ping",
                              "payload": {"msg": "olá"}}).replace('"', '\\"') + '"]'
win._cb(envelope)

assert win.sent, "router não respondeu (cérebro ainda surdo)"
resp = json.loads(win.sent[0][len("window.__dx_receive__('"):-3])
assert resp["status"] == "success" and resp["payload"]["pong"] == "olá", resp
print("✔ envelope-array decodificado — cérebro ouvindo:", resp["payload"])