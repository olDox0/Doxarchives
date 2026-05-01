# -*- coding: utf-8 -*-
# tools/diagnostics.py
import sys
import os
import platform
import struct
from pathlib import Path

from tools.io_utils import get_project_root

def check_index_integrity(index_dir: str) -> list:
    """Verifica se os arquivos de índice estão alinhados (PASC 8.1)."""
    errors = []
    idx_path = Path(index_dir)
    vocab = idx_path / "vocab.bin"
    
    if vocab.exists():
        size = vocab.stat().st_size
        # Cada entrada DEVE ter exatamente 40 bytes (ADR-001)
        if size % 40 != 0:
            errors.append(f"❌ Corrupção detectada: vocab.bin desalinhado ({size} bytes).")
    else:
        errors.append("⚠️ Arquivo vocab.bin ausente.")
        
    return errors

def check_db_health(db_path: str) -> list:
    """Verifica integridade do SQLite (PASC 8.9)."""
    import sqlite3
    errors = []
    if not os.path.exists(db_path):
        return ["❌ Banco de dados knowledge.db não encontrado."]
        
    try:
        conn = sqlite3.connect(db_path)
        # PRAGMA integrity_check é vital para detectar corrupção de queda de energia
        res = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if res != "ok":
            errors.append(f"❌ SQLite Corrupto: {res}")
        conn.close()
    except Exception as e:
        errors.append(f"❌ Erro ao acessar SQLite: {str(e)}")
    
    return errors

def run_full_diagnostic(data_dir: str):
    """Executa auditoria completa (PASC 8.15)."""
    print(f"\n🩺 [DIAGNOSTIC] Auditoria Nexus em: {data_dir}")
    
    db_errors = check_db_health(os.path.join(data_dir, "knowledge.db"))
    idx_errors = check_index_integrity(os.path.join(data_dir, "index"))
    
    all_errors = db_errors + idx_errors
    
    if not all_errors:
        print("✅ [OK] Sistema íntegro e pronto para busca.")
        return True
    else:
        for err in all_errors:
            print(f"  └─ {err}")
        return False

def run_environment_check():
    """Avalia se o hardware e software estão prontos para o Nexus."""
    print("🔍 [DIAGNOSTIC] Iniciando Verificação de Ambiente...")
    
    results = {
        "status": "PASS",
        "checks": []
    }

    # 1. Check Python Version
    py_ver = sys.version_info
    if py_ver.major < 3 or py_ver.minor < 9:
        results["status"] = "FAIL"
        results["checks"].append("❌ Python 3.9+ requerido.")
    else:
        results["checks"].append(f"✅ Python {py_ver.major}.{py_ver.minor}")

    # 2. Check Libraries Críticas (PASC 9.1)
    libs = ['zstandard', 'click', 'sqlite3']
    for lib in libs:
        try:
            __import__(lib)
            results["checks"].append(f"✅ Lib {lib} instalada.")
        except ImportError:
            results["status"] = "FAIL"
            results["checks"].append(f"❌ Lib {lib} AUSENTE.")

    # 3. Check Native Accelerator (PASC 8.17)
    root = get_project_root()
    ext = ".dll" if os.name == "nt" else ".so"
    dll_path = os.path.join(root, "native", f"doxaccel{ext}")
    if os.path.exists(dll_path):
        results["checks"].append("✅ Acelerador Nativo detectado.")
    else:
        results["checks"].append("⚠️ Acelerador Nativo ausente (Performance reduzida).")

    # Exibição
    for msg in results["checks"]:
        print(f"  └─ {msg}")
    
    return results["status"] == "PASS"

if __name__ == "__main__":
    if run_environment_check():
        print("\n🚀 Ambiente Seguro para Processamento.")
    else:
        print("\n❌ Falha no Diagnóstico. Corrija as dependências.")
        sys.exit(1)