# probe_horus_federation.py
"""Sonda de federação Typhon→Horus: localiza o fio partido da escrita."""
import sys, os, json, sqlite3
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path.cwd()))
SEP = "=" * 64
print(SEP + "\n🔬 SONDA: FEDERAÇÃO TYPHON → HORUS\n" + SEP)

# ── [1] Qual DB do Doxoade tem operational_logs e o que há nele? ──
print("\n[1] Bancos do Doxoade e a tabela operational_logs:")
target_db = None
for db in sorted((Path.home() / ".doxoade").rglob("*.db")):
    try:
        conn = sqlite3.connect(str(db), timeout=3)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        has = "operational_logs" in tables
        subs = ""
        if has:
            rows = conn.execute("SELECT subsystem, COUNT(*) FROM operational_logs GROUP BY subsystem").fetchall()
            subs = f"→ {rows}"
            if db.name == "doxoade.db":
                target_db = db
        conn.close()
        print(f"   {'✅' if has else '  '} {db.name:<45} logs={has} {subs}")
    except Exception as e:
        print(f"   ⚠️  {db.name}: {e}")
print(f"\n   → DB alvo da federação: {target_db}")

# ── [2] Escrita DIRETA no DB global funciona? ──
if target_db:
    print("\n[2] Teste de escrita DIRETA (sqlite3 puro):")
    try:
        conn = sqlite3.connect(str(target_db), timeout=5)
        conn.execute(
            "INSERT INTO operational_logs (timestamp, subsystem, action, data, pid) VALUES (?,?,?,?,?)",
            (datetime.now().isoformat(), "TYPHON", "SONDA_DIRETA", json.dumps({"motivo": "sonda"}), os.getpid()))
        conn.commit()
        n = conn.execute("SELECT COUNT(*) FROM operational_logs WHERE subsystem='TYPHON'").fetchone()[0]
        conn.close()
        print(f"   ✅ Escrita direta OK. Total de linhas TYPHON no DB: {n}")
    except Exception as e:
        print(f"   ❌ Escrita direta FALHOU: {type(e).__name__}: {e}")

# ── [3] A ponte do Typhon (horus_bridge) escreve? ──
print("\n[3] Teste da ponte Typhon (horus_bridge.heartbeat):")
try:
    from src.houses.typhon_chaos.horus_bridge import heartbeat, _locate_doxoade_db, _write_doxoade
    print(f"   _write_doxoade presente: {callable(_write_doxoade)}")
    print(f"   _locate_doxoade_db() → {_locate_doxoade_db()}")
    rec = heartbeat("TYPHON", "SONDA_PONTE", {"motivo": "sonda_ponte", "f": "sonda_ponte"})
    print(f"   heartbeat emitido: {rec['subsystem']}/{rec['action']}")
    if target_db:
        conn = sqlite3.connect(str(target_db), timeout=5)
        n = conn.execute("SELECT COUNT(*) FROM operational_logs WHERE action='SONDA_PONTE'").fetchone()[0]
        conn.close()
        print(f"   → linhas SONDA_PONTE no DB global: {n}")
except Exception as e:
    import traceback
    print(f"   ❌ Falha na ponte: {type(e).__name__}: {e}")
    traceback.print_exc()

print("\n" + SEP)