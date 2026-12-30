# src/houses/typhon_chaos/horus_bridge.py
# -*- coding: utf-8 -*-
"""
TYPHON ⇄ HORUS — ponte de observabilidade federada (soberana).
Ma'at (mesma do core.py): LOCALIZAR, não importar. O DB real do Doxoade
vive em <raiz_doxoade>/data/doxoade.db (ditado pelo core_locator deles);
nós o descobrimos por varredura rasa de irmão, com override por env.
"""
import json
import os
import re
import sqlite3
from pathlib import Path
from datetime import datetime

_HERE = Path(__file__).resolve().parent
_THOTH_ROOT = _HERE.parents[3]
_LOCAL_HB = _HERE.parents[2] / "data" / "logs" / "typhon_heartbeats.jsonl"

_DOX_DB_CACHE = {"path": None, "checked": False}


def _has_op_logs(db: Path) -> bool:
    try:
        conn = sqlite3.connect(str(db), timeout=2)
        ok = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name='operational_logs'"
        ).fetchone() is not None
        conn.close()
        return ok
    except Exception:
        return False


def _iter_doxoade_data_dirs(anchor: Path, depth: int = 2):
    """
    Gera candidatos <…>/doxoade/data descendo até `depth` níveis.
    Cobre: <anchor>/doxoade/data, <anchor>/<filho>/doxoade/data e
    <anchor>/<filho>/<neto>/doxoade/data (ex: Projeto OADE/doxoade).
    """
    yield anchor / "doxoade" / "data"
    frontier = [anchor]
    for _ in range(depth):
        nxt = []
        for d in frontier:
            try:
                children = [c for c in d.iterdir() if c.is_dir()]
            except OSError:
                continue
            for c in children:
                yield c / "doxoade" / "data"
                nxt.append(c)
        frontier = nxt


def _locate_doxoade_db():
    """Resolve o operational_logs REAL do Doxoade (o que o Hórus lê)."""
    if _DOX_DB_CACHE["checked"]:
        return _DOX_DB_CACHE["path"]
    _DOX_DB_CACHE["checked"] = True
    # 1) override explícito (CI, layout exótico)
    env = os.environ.get("DOXOADE_GLOBAL_DB")
    if env and Path(env).exists() and _has_op_logs(Path(env)):
        _DOX_DB_CACHE["path"] = Path(env)
        return Path(env)
    # 2) varredura rasa de irmão (sobe 4 níveis, desce 2)
    anchor = _THOTH_ROOT
    for _ in range(4):
        for data_dir in _iter_doxoade_data_dirs(anchor, depth=2):
            cand = data_dir / "doxoade.db"
            if cand.exists() and _has_op_logs(cand):
                _DOX_DB_CACHE["path"] = cand
                return cand
        parent = anchor.parent
        if parent == anchor:
            break
        anchor = parent
    # 3) último recurso (local legado)
    legacy = Path.home() / ".doxoade" / "doxoade.db"
    if legacy.exists() and _has_op_logs(legacy):
        _DOX_DB_CACHE["path"] = legacy
        return legacy
    return None


def _write_doxoade(rec):
    """Commit síncrono no operational_logs real (melhor esforço)."""
    db = _locate_doxoade_db()
    if not db:
        return
    try:
        conn = sqlite3.connect(str(db), timeout=5)
        conn.execute(
            "INSERT INTO operational_logs (timestamp, subsystem, action, data, pid) "
            "VALUES (?, ?, ?, ?, ?)",
            (rec["timestamp"], rec["subsystem"], rec["action"],
             json.dumps(rec["data"], ensure_ascii=False), rec["pid"]))
        conn.commit()
        conn.close()
    except Exception:
        pass


def _write_local(rec):
    try:
        _LOCAL_HB.parent.mkdir(parents=True, exist_ok=True)
        with open(_LOCAL_HB, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def heartbeat(subsystem, action, details):
    details = dict(details or {})
    if "f" not in details and "motivo" in details:
        details["f"] = details["motivo"]
    rec = {
        "timestamp": datetime.now().isoformat(),
        "subsystem": subsystem.upper(),
        "action": action.upper(),
        "data": details,
        "pid": os.getpid(),
    }
    _write_local(rec)
    _write_doxoade(rec)
    return rec


def read_heartbeats(limit=400):
    recs = []
    if _LOCAL_HB.exists():
        try:
            lines = _LOCAL_HB.read_text(encoding="utf-8", errors="ignore").splitlines()
            for line in lines[-limit:]:
                if line.strip():
                    try:
                        recs.append(json.loads(line))
                    except Exception:
                        pass
        except Exception:
            pass
    return recs


def render_timeline(recs, tree=None):
    stack = 0
    for r in recs:
        action = (r.get("action") or "").upper()
        data = r.get("data") or {}
        name = data.get("motivo", data.get("f", data.get("func", "???")))
        sub = r.get("subsystem", "?")
        if action in ("ENTER", "FUNCTION_IN", "CHAOS_INJECT"):
            print(f"{'  ' * stack}[{sub}] ➔ {name}")
            stack += 1
        elif action in ("EXIT", "FUNCTION_OUT", "CHAOS_VERDICT"):
            stack = max(0, stack - 1)
            print(f"{'  ' * stack}[{sub}] ⇠ {name} ({data.get('status', 'SUCCESS')})")
        elif "ERROR" in action or "CRASH" in action:
            blob = action + " " + json.dumps(data, ensure_ascii=False)
            hit = None
            if tree:
                for fm in tree.failures.values():
                    if any(re.search(s, blob) for s in fm.symptoms):
                        hit = fm
                        break
            indent = "  " * max(0, stack - 1)
            print(f"{indent}❌ [{sub}] {action}: {name}")
            if hit:
                print(f"{indent}   🌀 Typhon: [{hit.id}] 💬 {hit.dev_comment}")
        else:
            print(f"{'  ' * stack}[{sub}] {action}: {name}")