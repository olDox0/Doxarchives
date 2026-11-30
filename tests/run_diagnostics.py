# run_diagnostics.py
# -*- coding: utf-8 -*-
"""
Atalho Soberano para o Diagnóstico do Thotharchive.
Executa o diagnóstico completo no banco de dados real.
"""
import os
import sys
from pathlib import Path

# Blindagem do Path
project_root = Path(__file__).resolve().parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from src.houses.thoth_engine.diagnostics import ThothDiagnostics
from utils.doxcolors import Fore, Style

def main():
    db_path = project_root / "data" / "thoth_sap.db"
    
    if not db_path.exists():
        print(f"{Fore.RED}❌ Erro: Banco de dados não encontrado em {db_path}{Style.RESET_ALL}")
        print(f"   Rode 'python main.py' primeiro para gerar o banco.")
        return

    print(f"{Fore.CYAN}🔬 [THOTH DIAGNOSTICS] Analisando banco real...{Style.RESET_ALL}")
    
    diag = ThothDiagnostics(str(db_path))
    try:
        diag.run_full_diagnostic()
    finally:
        diag.close()

if __name__ == "__main__":
    main()