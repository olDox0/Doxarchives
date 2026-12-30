# main.py
# -*- coding: utf-8 -*-
"""
Thotharchive Main Orchestrator.
Ponto de entrada oficial do Silo. Configura o ambiente e inicia o Pipeline SAP/Strap.
"""
import os
import sys
from pathlib import Path

# 🛡️ 1. Blindagem do Path: Garante que a raiz do projeto esteja no sys.path
project_root = Path(__file__).resolve().parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# 🛡️ 2. Injeção do DNA Doxoade (Opcional, mas recomendado para telemetria)
try:
    from utils.nexus import monitor, ignite
    Fore, Style = ignite()
    DOXOADE_MODE = True
except ImportError:
    # Fallback seguro se rodar fora do ecossistema Doxoade
    class MockFore:
        def __getattr__(self, name): return ""
    Fore = MockFore()
    Style = type('Style', (), {'RESET_ALL': ''})()
    DOXOADE_MODE = False

@monitor if DOXOADE_MODE else lambda f: f
def main():
    print(f"{Fore.CYAN}🚀 Iniciando Thotharchive Pipeline (SAP/Strap)...{Style.RESET_ALL}")
    
    try:
        from src.houses.thoth_engine.strap_pipeline import StrapPipeline
        
        zim_file = project_root / "data" / "zim" / "wikipedia_en_chemistry_nopic_2026-04.zim"
        db_file = project_root / "data" / "thoth_sap.db"
        
        if not zim_file.exists():
            print(f"{Fore.RED}❌ Erro: Arquivo ZIM não encontrado em {zim_file}{Style.RESET_ALL}")
            return
        
        # 🔥 MUDANÇA: Passa use_kiwix=True
        pipeline = StrapPipeline(str(zim_file), str(db_file), use_kiwix=True)
        
        import asyncio
        asyncio.run(pipeline.run())
        
    except ImportError as e:
        print(f"{Fore.RED}🚨 Falha na importação: {e}{Style.RESET_ALL}")
    except Exception as e:
        print(f"{Fore.RED}🚨 Erro crítico: {e}{Style.RESET_ALL}")
        if DOXOADE_MODE:
            from utils.rescue import activate_protocol
            import traceback
            activate_protocol(traceback.format_exc())

if __name__ == "__main__":
    main()