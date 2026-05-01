# -*- coding: utf-8 -*-
# tools/processing_utils.py
import time
import os

# [FIX] Importação em nível de módulo (Boot-time único)
try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False

class PerformanceMonitor:
    def __init__(self):
        self.start_time = time.time()
        if HAS_PSUTIL:
            self._proc = psutil.Process(os.getpid())
        
    def get_ram_usage(self):
        if not HAS_PSUTIL: return 0
        return self._proc.memory_info().rss / 1024 / 1024

    def throttle(self, ram_limit_mb=1024):
        """Pausa o processamento se a RAM exceder o limite (PASC 8.14)."""
        current_ram = self.get_ram_usage()
        if current_ram > ram_limit_mb:
            # PASC 6.11: Mensagem assíncrona/log
            print(f"\n⚠️ [WELLPRO] RAM Alta ({current_ram:.1f}MB). Estabilizando...")
            time.sleep(2) # Coleta de lixo forçada do OS