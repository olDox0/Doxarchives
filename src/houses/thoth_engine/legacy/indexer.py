# src/houses/thoth_engine/indexer.py
# -*- coding: utf-8 -*-
"""
HadesIndexer v7.0 — Compressão Zstd Pura + Dicionário Treinado.
Estratégia simplificada: 1 compressor, 1 decompressor, round-trip garantido.
"""
import sqlite3
import os
import time
import gc
import zstandard as zstd
import psutil
from pathlib import Path
from utils.doxcolors import Fore, Style


class HadesIndexer:
    def __init__(self, db_path: str, dict_path: str = None, batch_size: int = 500, ram_limit_mb: int = 200):
        self.db_path = db_path
        self.batch_size = batch_size
        self.ram_limit_mb = ram_limit_mb
        self._current_batch = []
        
        # Carrega dicionário Zstd se disponível
        if dict_path and Path(dict_path).exists():
            with open(dict_path, 'rb') as f:
                dict_data = zstd.ZstdCompressionDict(f.read())
            self.cctx = zstd.ZstdCompressor(level=9, dict_data=dict_data)
            self.dict_loaded = True
        else:
            self.cctx = zstd.ZstdCompressor(level=9)
            self.dict_loaded = False
        
        self._proc = psutil.Process(os.getpid())
        self._init_schema()
        self._telemetry = {
            'compress_time': 0.0,
            'db_write_time': 0.0,
            'peak_ram_mb': 0.0,
            'batches': 0,
            'gc_collections': 0,
            'dict_loaded': self.dict_loaded
        }
        self._last_gc_time = time.monotonic()

    def _init_schema(self):
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("PRAGMA journal_mode=OFF")
            conn.execute("PRAGMA synchronous=OFF")
            conn.execute("PRAGMA cache_size=-8000")
            
            conn.execute("""
                CREATE TABLE IF NOT EXISTS articles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT UNIQUE,
                    title TEXT,
                    compressed_content BLOB,
                    raw_size INTEGER
                )
            """)
            
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5(
                    title,
                    content,
                    content='',
                    tokenize='porter unicode61 remove_diacritics 2'
                )
            """)
            conn.commit()
        finally:
            conn.close()

    def _check_memory(self):
        """WellPro Otimizado: GC agressivo em vez de sleep infinito."""
        ram_mb = self._proc.memory_info().rss / (1024 * 1024)
        self._telemetry['peak_ram_mb'] = max(self._telemetry['peak_ram_mb'], ram_mb)
        now = time.monotonic()
        
        if ram_mb > self.ram_limit_mb and (now - self._last_gc_time) > 5.0:
            gc.collect()
            self._telemetry['gc_collections'] += 1
            self._last_gc_time = now
            ram_after = self._proc.memory_info().rss / (1024 * 1024)
            if ram_after > self.ram_limit_mb * 1.5:
                print(f"\n{Fore.YELLOW}⚠️  [WELLPRO] RAM Crítica ({ram_after:.0f}MB). Pausando 1s...{Style.RESET_ALL}")
                time.sleep(1)

    def add_article(self, path: str, title: str, clean_content: str, raw_size: int):
        """Comprime e adiciona ao buffer."""
        t0 = time.perf_counter()
        compressed = self.cctx.compress(clean_content.encode('utf-8'))
        self._telemetry['compress_time'] += (time.perf_counter() - t0)
        
        self._current_batch.append((path, title, compressed, clean_content, raw_size))
        
        if len(self._current_batch) >= self.batch_size:
            self.flush_to_hades()
        
        if len(self._current_batch) % 500 == 0:
            self._check_memory()

    def flush_to_hades(self):
        if not self._current_batch:
            return
        
        t0 = time.perf_counter()
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("PRAGMA synchronous=OFF")
            conn.execute("BEGIN TRANSACTION")
            
            conn.executemany("""
                INSERT OR IGNORE INTO articles (path, title, compressed_content, raw_size)
                VALUES (?, ?, ?, ?)
            """, [(row[0], row[1], row[2], row[4]) for row in self._current_batch])
            
            for row in self._current_batch:
                article_id = conn.execute(
                    "SELECT id FROM articles WHERE path = ?", (row[0],)
                ).fetchone()
                if article_id:
                    conn.execute(
                        "INSERT INTO articles_fts (rowid, title, content) VALUES (?, ?, ?)",
                        (article_id[0], row[1], row[3])
                    )
            
            conn.commit()
            self._telemetry['batches'] += 1
            self._telemetry['db_write_time'] += (time.perf_counter() - t0)
            print(f"   {Fore.GREEN}✔{Style.RESET_ALL} Batch {self._telemetry['batches']}: {len(self._current_batch)} artigos.")
        except Exception as e:
            conn.rollback()
            print(f"   {Fore.RED}✘ Erro: {e}{Style.RESET_ALL}")
        finally:
            conn.close()
            self._current_batch.clear()
            gc.collect()

    def optimize(self):
        """Otimiza o banco após indexação."""
        conn = sqlite3.connect(self.db_path)
        try:
            print(f"\n{Fore.CYAN}🧹 [HADES] Otimizando FTS5...{Style.RESET_ALL}")
            conn.execute("INSERT INTO articles_fts(articles_fts) VALUES('optimize')")
            conn.execute("VACUUM")
            conn.commit()
        finally:
            conn.close()

    def get_stats(self):
        """Retorna estatísticas do banco."""
        conn = sqlite3.connect(self.db_path)
        try:
            count = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
            total_compressed = conn.execute("SELECT SUM(length(compressed_content)) FROM articles").fetchone()[0] or 0
            total_raw = conn.execute("SELECT SUM(raw_size) FROM articles").fetchone()[0] or 0
            db_size = os.path.getsize(self.db_path)
            
            return {
                'count': count,
                'total_compressed': total_compressed,
                'total_raw': total_raw,
                'db_size_mb': db_size / 1024 / 1024,
                'avg_size_per_article_kb': (total_compressed / count / 1024) if count > 0 else 0,
                'compression_ratio': (total_compressed / total_raw * 100) if total_raw > 0 else 0
            }
        finally:
            conn.close()

    def print_telemetry(self):
        """Imprime telemetria de performance."""
        print(f"\n{Fore.CYAN}📊 [TELEMETRY] HadesIndexer v7.0 (Zstd Puro){Style.RESET_ALL}")
        print(f"   ├─ Dicionário Zstd: {'✅ Carregado' if self._telemetry['dict_loaded'] else '❌ Não carregado'}")
        print(f"   ├─ Tempo de compressão: {self._telemetry['compress_time']:.2f}s")
        print(f"   ├─ Tempo de escrita DB: {self._telemetry['db_write_time']:.2f}s")
        print(f"   ├─ Pico RAM: {self._telemetry['peak_ram_mb']:.1f} MB")
        print(f"   ├─ Batches: {self._telemetry['batches']}")
        print(f"   └─ GC collections: {self._telemetry['gc_collections']}")