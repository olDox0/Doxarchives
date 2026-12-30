# debug_gui.py
# -*- coding: utf-8 -*-
"""
Diagnóstico Avançado — Identifica por que a GUI fecha sozinha
"""
import sys
import os
import logging
import traceback
from pathlib import Path

# Configurar logging verboso
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler('debug_gui.log', encoding='utf-8'),
        logging.StreamHandler(sys.stderr)
    ]
)
logger = logging.getLogger('thoth.diagnostic')

# Capturar sys.exit para descobrir quem está fechando
_original_exit = sys.exit
def _tracked_exit(code=0):
    logger.critical(f"🚨 sys.exit({code}) chamado!")
    logger.critical("Stack trace de quem chamou sys.exit:")
    logger.critical("".join(traceback.format_stack()))
    _original_exit(code)
sys.exit = _tracked_exit

# Capturar exceções não tratadas
def _exception_handler(exc_type, exc_value, exc_tb):
    logger.critical(f"🔥 EXCEÇÃO NÃO CAPTURADA: {exc_type.__name__}: {exc_value}")
    logger.critical("".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
    sys.__excepthook__(exc_type, exc_value, exc_tb)
sys.excepthook = _exception_handler

logger.info("=" * 70)
logger.info("🔍 Iniciando diagnóstico avançado da GUI")
logger.info("=" * 70)

try:
    # Importar componentes
    logger.info("📦 Importando ThothWindow...")
    from src.houses.benzaiten_gui.thoth_window import ThothWindow
    logger.info("✅ ThothWindow importado")
    
    # Configurar paths
    db_path = "data/thoth_zstd_v8.db"
    dict_path = "data/thoth_dictionary.zdict"
    
    logger.info(f"📂 Banco: {db_path} (existe: {Path(db_path).exists()})")
    logger.info(f"📚 Dicionário: {dict_path} (existe: {Path(dict_path).exists()})")
    
    # Criar janela
    logger.info("🏗️  Instanciando ThothWindow...")
    win = ThothWindow(db_path=db_path, dict_path=dict_path)
    logger.info("✅ ThothWindow instanciado")
    
    logger.info("🎯 Chamando win.run()...")
    logger.info("   (A janela deve abrir agora. Feche-a manualmente para continuar)")
    
    win.run()
    
    logger.info("✅ win.run() retornou normalmente (janela foi fechada pelo usuário)")
    
except KeyboardInterrupt:
    logger.info("⌨️  KeyboardInterrupt recebido (Ctrl+C)")
except Exception as e:
    logger.critical(f"❌ Erro fatal: {type(e).__name__}: {e}")
    logger.critical("".join(traceback.format_exception(type(e), e, e.__traceback__)))
    sys.exit(1)

logger.info("=" * 70)
logger.info("🏁 Diagnóstico concluído")
logger.info("=" * 70)