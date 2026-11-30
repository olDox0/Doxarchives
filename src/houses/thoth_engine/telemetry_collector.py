# src/houses/thoth_engine/telemetry_collector.py
# -*- coding: utf-8 -*-
"""
TelemetryCollector — Coleta métricas em tempo real durante a indexação.
Compliance: PASC 8.15 (Fail-Control), PASC 6.4 (Well-Processing).
"""
import time
import psutil
import json
from pathlib import Path
from datetime import datetime

try:
    from utils.doxcolors import Fore, Style
except ImportError:
    class _Mock:
        def __getattr__(self, name): return ""
    Fore = Style = _Mock()

class TelemetryCollector:
    """Coleta métricas de performance durante a execução do pipeline."""
    
    def __init__(self, output_path: str = "data/telemetry.json"):
        self.output_path = Path(output_path)
        self.start_time = time.time()
        self.process = psutil.Process()
        self.metrics = {
            'start_time': datetime.now().isoformat(),
            'articles_extracted': 0,
            'articles_processed': 0,
            'articles_indexed': 0,
            'peak_ram_mb': 0.0,
            'avg_cpu_percent': 0.0,
            'cpu_samples': [],
            'ram_samples': [],
            'batches_completed': 0,
            'errors': [],
            'warnings': []
        }
        self._sample_interval = 1.0  # Coleta a cada 1 segundo
        self._last_sample = 0
    
    def sample(self):
        """Coleta uma amostra de CPU/RAM se passou tempo suficiente."""
        now = time.time()
        if now - self._last_sample >= self._sample_interval:
            try:
                cpu = self.process.cpu_percent(interval=0.1)
                ram = self.process.memory_info().rss / (1024 * 1024)
                
                self.metrics['cpu_samples'].append(cpu)
                self.metrics['ram_samples'].append(ram)
                self.metrics['peak_ram_mb'] = max(self.metrics['peak_ram_mb'], ram)
                
                self._last_sample = now
            except Exception as e:
                self.metrics['warnings'].append(f"Erro ao coletar métrica: {e}")
    
    def update_stats(self, extracted: int = 0, processed: int = 0, indexed: int = 0, batch: bool = False):
        """Atualiza contadores de artigos."""
        self.metrics['articles_extracted'] += extracted
        self.metrics['articles_processed'] += processed
        self.metrics['articles_indexed'] += indexed
        if batch:
            self.metrics['batches_completed'] += 1
        self.sample()
    
    def log_error(self, error: str):
        """Registra um erro."""
        self.metrics['errors'].append({
            'timestamp': datetime.now().isoformat(),
            'error': error
        })
    
    def log_warning(self, warning: str):
        """Registra um aviso."""
        self.metrics['warnings'].append({
            'timestamp': datetime.now().isoformat(),
            'warning': warning
        })
    
    def save(self):
        """Salva as métricas em JSON."""
        # Calcula médias
        if self.metrics['cpu_samples']:
            self.metrics['avg_cpu_percent'] = sum(self.metrics['cpu_samples']) / len(self.metrics['cpu_samples'])
        
        # Remove listas de amostras (muito grandes para JSON)
        final_metrics = {k: v for k, v in self.metrics.items() 
                        if k not in ['cpu_samples', 'ram_samples']}
        
        # Adiciona estatísticas derivadas
        elapsed = time.time() - self.start_time
        final_metrics['elapsed_seconds'] = elapsed
        final_metrics['articles_per_second'] = (
            final_metrics['articles_indexed'] / elapsed if elapsed > 0 else 0
        )
        final_metrics['end_time'] = datetime.now().isoformat()
        
        # Salva
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.output_path, 'w', encoding='utf-8') as f:
            json.dump(final_metrics, f, indent=2, ensure_ascii=False)
        
        print(f"\n{Fore.CYAN}📊 [TELEMETRY] Métricas salvas em: {self.output_path}{Style.RESET_ALL}")
        print(f"   ├─ Artigos indexados: {final_metrics['articles_indexed']}")
        print(f"   ├─ Tempo total: {elapsed:.2f}s")
        print(f"   ├─ Velocidade: {final_metrics['articles_per_second']:.1f} art/s")
        print(f"   ├─ Pico RAM: {final_metrics['peak_ram_mb']:.1f} MB")
        print(f"   └─ CPU médio: {final_metrics['avg_cpu_percent']:.1f}%")
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            self.log_error(f"Exceção: {exc_type.__name__}: {exc_val}")
        self.save()