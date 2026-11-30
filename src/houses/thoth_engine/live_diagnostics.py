# src/houses/thoth_engine/live_diagnostics.py
# -*- coding: utf-8 -*-
"""
LiveDiagnostics — Monitor de Diagnóstico em Tempo Real (Horus Eye).
Dashboard ASCII ao vivo com métricas vitais durante a execução do pipeline.
Compliance: PASC 6.4 (Well-Processing), PASC 8.15 (Fail-Control).
"""
import os
import time
import threading
import psutil
from pathlib import Path
from datetime import datetime, timedelta
from utils.doxcolors import Fore, Style

class LiveDiagnostics:
    """Dashboard ao vivo com métricas de CPU/RAM/Throughput/ETA."""
    
    def __init__(self, pipeline, db_path: str, zim_size_mb: float):
        self.pipeline = pipeline
        self.db_path = Path(db_path)
        self.zim_size_mb = zim_size_mb
        self.process = psutil.Process(os.getpid())
        self.start_time = time.time()
        self.running = False
        self.thread = None
        
        # Histórico para calcular médias móveis
        self.history = {
            'articles': [],
            'timestamps': [],
            'ram_samples': [],
            'cpu_samples': []
        }
        self.peak_ram = 0.0
        self.peak_cpu = 0.0
        
    def start(self):
        """Inicia o monitor em thread separada."""
        self.running = True
        # Imprime uma linha vazia que será sobrescrita
        print("")
        self.thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self.thread.start()
        
    def stop(self):
        """Para o monitor e imprime o relatório final."""
        self.running = False
        if self.thread:
            self.thread.join(timeout=2.0)
        self._print_final_report()
        
    def _monitor_loop(self):
        """Loop principal do monitor (2s de intervalo)."""
        last_count = 0
        last_time = time.time()
        
        while self.running:
            try:
                current_count = self.pipeline.stats.get('indexed', 0)
                current_time = time.time()
                
                # Calcula throughput (artigos/segundo)
                delta_time = current_time - last_time
                delta_articles = current_count - last_count
                throughput = delta_articles / delta_time if delta_time > 0 else 0
                
                # Coleta métricas
                ram_mb = self.process.memory_info().rss / (1024 * 1024)
                cpu_pct = self.process.cpu_percent(interval=0.1)
                
                self.peak_ram = max(self.peak_ram, ram_mb)
                self.peak_cpu = max(self.peak_cpu, cpu_pct)
                
                # Atualiza histórico
                self.history['articles'].append(current_count)
                self.history['timestamps'].append(current_time)
                self.history['ram_samples'].append(ram_mb)
                self.history['cpu_samples'].append(cpu_pct)
                
                # Mantém apenas últimos 30 samples
                for key in self.history:
                    if len(self.history[key]) > 30:
                        self.history[key] = self.history[key][-30:]
                
                # Renderiza dashboard
                self._render_dashboard(
                    current_count, throughput, ram_mb, cpu_pct,
                    current_time - self.start_time
                )
                
                last_count = current_count
                last_time = current_time
                
            except Exception as e:
                pass  # Silencioso: não pode quebrar o pipeline
            
            time.sleep(2.0)
    
    def _render_dashboard(self, count, throughput, ram_mb, cpu_pct, elapsed):
        """Renderiza dashboard compacto em UMA linha (Windows-friendly)."""
        # Throughput baseado na velocidade média real
        avg_throughput = count / elapsed if elapsed > 0 else 0
        
        # Tamanho do DB
        db_size_mb = self.db_path.stat().st_size / (1024 * 1024) if self.db_path.exists() else 0
        
        # Barras compactas (8 chars)
        ram_bar = self._bar(ram_mb, 500, 8)
        cpu_bar = self._bar(cpu_pct, 100, 8)
        
        # Cores dinâmicas
        ram_color = Fore.GREEN if ram_mb < 250 else (Fore.YELLOW if ram_mb < 400 else Fore.RED)
        cpu_color = Fore.GREEN if cpu_pct < 50 else (Fore.YELLOW if cpu_pct < 80 else Fore.RED)
        
        # UMA linha compacta (Windows-friendly, sem escape sequences verticais)
        line = (
            f"\r\033[K"  # Carriage return + Clear line
            f"{Fore.CYAN}⚡{Fore.WHITE}{count:>6,}"
            f" {Fore.CYAN}🚀{Fore.WHITE}{avg_throughput:>5.1f}/s"
            f" {Fore.CYAN}⏱️{Fore.WHITE}{self._fmt_time(elapsed)}"
            f" {Fore.CYAN}💾{Fore.WHITE}{db_size_mb:>5.1f}MB"
            f" {Fore.CYAN}🧠{ram_color}[{ram_bar}]{ram_mb:>4.0f}M"
            f" {Fore.CYAN}⚙️{cpu_color}[{cpu_bar}]{cpu_pct:>4.0f}%"
            f" {Fore.CYAN}📈{Fore.YELLOW}Pk:{self.peak_ram:>4.0f}M/{self.peak_cpu:>4.0f}%"
            f" {Fore.CYAN}🛑{Fore.WHITE}{self.pipeline.stats.get('pitstops', 0):>2}"
            f"{Style.RESET_ALL}"
        )
        
        # Sobrescreve a linha atual (funciona perfeitamente no Windows)
        sys.stdout.write(line)
        sys.stdout.flush()
    
    def _bar(self, value, max_value, width):
        """Gera uma barra de progresso ASCII colorida (compacta)."""
        filled = int((value / max_value) * width)
        filled = max(0, min(filled, width))
        empty = width - filled
        
        if value / max_value < 0.5:
            color = Fore.GREEN
        elif value / max_value < 0.8:
            color = Fore.YELLOW
        else:
            color = Fore.RED
            
        return f"{color}{'█' * filled}{Fore.WHITE}{'░' * empty}{Style.RESET_ALL}"
    
    def _fmt_time(self, seconds):
        """Formata segundos em HH:MM:SS."""
        return str(timedelta(seconds=int(seconds)))
    
    def _print_final_report(self):
        """Imprime relatório final após o término."""
        # Pula linha para não sobrescrever o último dashboard
        print("")
        
        elapsed = time.time() - self.start_time
        total_articles = self.pipeline.stats.get('indexed', 0)
        avg_throughput = total_articles / elapsed if elapsed > 0 else 0
        integrity_status = self._verify_db_integrity()
        
        # Relatório compacto (5 linhas)
        report = (
            f"\n{Fore.CYAN}╔══════════════════════════════════════════════════════════╗\n"
            f"║ {Fore.GREEN}🏆 RELATÓRIO FINAL — HORUS EYE{Fore.CYAN}                          ║\n"
            f"╠══════════════════════════════════════════════════════════╣\n"
            f"║ {Fore.WHITE}📊 Artigos : {Fore.GREEN}{total_articles:>10,}{Fore.WHITE}  │  ⏱️  {Fore.YELLOW}{self._fmt_time(elapsed)}{Fore.WHITE}  │  🚀 {Fore.GREEN}{avg_throughput:>6.1f} art/s{Fore.CYAN}  ║\n"
            f"║ {Fore.WHITE}🧠 Pico RAM: {Fore.YELLOW}{self.peak_ram:>8.1f} MB{Fore.WHITE} │  ⚙️  CPU: {Fore.YELLOW}{self.peak_cpu:>6.1f}%{Fore.WHITE} │  💾 {Fore.MAGENTA}{self.db_path.stat().st_size/(1024*1024) if self.db_path.exists() else 0:>6.2f} MB{Fore.CYAN}  ║\n"
            f"║ {Fore.WHITE}🛑 Pitstops: {Fore.MAGENTA}{self.pipeline.stats.get('pitstops', 0):>8}{Fore.WHITE}  │  🔐 DB: {integrity_status}{Fore.CYAN}                   ║\n"
            f"╚══════════════════════════════════════════════════════════╝{Style.RESET_ALL}\n"
        )
        print(report)
    
    def _verify_db_integrity(self):
        """Verifica integridade do SQLite."""
        import sqlite3
        try:
            conn = sqlite3.connect(str(self.db_path))
            result = conn.execute("PRAGMA integrity_check").fetchone()[0]
            conn.close()
            if result == "ok":
                return f"{Fore.GREEN}✅ OK{Style.RESET_ALL}"
            else:
                return f"{Fore.RED}❌ {result}{Style.RESET_ALL}"
        except Exception as e:
            return f"{Fore.RED}❌ Erro: {e}{Style.RESET_ALL}"


# Precisa importar sys no topo do módulo
import sys