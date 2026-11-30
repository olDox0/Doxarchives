# src/houses/thoth_engine/hades_indexer_v8.py
# -*- coding: utf-8 -*-
"""
HadesIndexer v8.0 — Compressão Zstd Vetorizada + Raw Size Correto.
CORREÇÕES:
1. raw_size = tamanho do clean_text (não do HTML original)
2. Compressor Zstd com dicionário vetorizado
3. Telemetria de compressão por artigo
"""
import sqlite3
import os
import time
import gc
import psutil
from pathlib import Path
from typing import Optional
from .zstd_vector_compressor import ZstdVectorCompressor
from utils.doxcolors import Fore, Style


class HadesIndexerV8:
    """Indexador com compressão Zstd vetorizada."""
    
    def __init__(self, db_path: str, dict_path: str = None, 
                 batch_size: int = 500, ram_limit_mb: int = 200):
        self.db_path = db_path
        self.batch_size = batch_size
        self.ram_limit_mb = ram_limit_mb
        self._current_batch = []
        
        # Inicializa compressor vetorizado
        if dict_path and Path(dict_path).exists():
            self.compressor = ZstdVectorCompressor(dict_path, level=9)
            self.dict_loaded = True
        else:
            # Fallback: Zstd sem dicionário
            import zstandard as zstd
            self.compressor = zstd.ZstdCompressor(level=9)
            self.dict_loaded = False
            print(f"{Fore.YELLOW}⚠️  Dicionário não encontrado, usando Zstd puro{Style.RESET_ALL}")
        
        self._proc = psutil.Process(os.getpid())
        self._init_schema()
        
        self._telemetry = {
            'compress_time': 0.0,
            'db_write_time': 0.0,
            'peak_ram_mb': 0.0,
            'batches': 0,
            'gc_collections': 0,
            'dict_loaded': self.dict_loaded,
            'articles_compressed': 0,
            'total_raw_bytes': 0,
            'total_compressed_bytes': 0,
        }
        self._last_gc_time = time.monotonic()
    
        # PatternStore (opcional)
        self.pattern_store = None
        self.use_patterns = False

    def load_pattern_store(self, pattern_path: str = None):
        """Carrega o PatternStore para compressão por padrões."""
        from .pattern_store import PatternStore
        if pattern_path is None:
            pattern_path = str(Path(self.db_path).parent / "thoth_patterns.ptst")
        if Path(pattern_path).exists():
            self.pattern_store = PatternStore(pattern_path)
            self.use_patterns = True
            print(f"{Fore.GREEN}✅ PatternStore carregado: {Path(pattern_path).name}{Style.RESET_ALL}")
            print(f"   📐 Template: {'sim' if self.pattern_store.has_template else 'não'}")
            print(f"   🎨 CSS patterns: {self.pattern_store.css_count}")
            print(f"   📝 Line patterns: {self.pattern_store.line_count}")
        else:
            print(f"{Fore.YELLOW}⚠️  PatternStore não encontrado: {pattern_path}{Style.RESET_ALL}")
    
    def _init_schema(self):
        """Cria o esquema do banco com FTS5 enxuto."""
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
            # FTS5 CONTENTLESS — indexa apenas título + resumo
            # NÃO armazena o texto completo internamente
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5(
                    title,
                    summary,
                    content='',
                    tokenize='porter unicode61 remove_diacritics 2'
                )
            """)
            conn.commit()
        finally:
            conn.close()
    
    def _check_memory(self):
        """WellPro: GC agressivo se RAM crítica."""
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
    
    def add_article(self, path: str, title: str, clean_content: str, html_content: str = None):
        """Adiciona artigo ao buffer."""
        t0 = time.perf_counter()

        if self.dict_loaded:
            compressed, raw_size = self.compressor.compress_text(clean_content)
        else:
            data = clean_content.encode('utf-8')
            compressed = self.compressor.compress(data)
            raw_size = len(data)

        self._telemetry['compress_time'] += (time.perf_counter() - t0)
        self._telemetry['articles_compressed'] += 1
        self._telemetry['total_raw_bytes'] += raw_size
        self._telemetry['total_compressed_bytes'] += len(compressed)

        self._current_batch.append((path, title, compressed, clean_content, raw_size))

        if len(self._current_batch) >= self.batch_size:
            self.flush_to_hades()
        if len(self._current_batch) % 500 == 0:
            self._check_memory()

    def flush_to_hades(self):
        """Grava batch no banco com FTS5 enxuto (otimizado)."""
        if not self._current_batch:
            return
        t0 = time.perf_counter()
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("PRAGMA synchronous=OFF")
            conn.execute("BEGIN TRANSACTION")
            
            # Insert dos artigos
            conn.executemany("""
                INSERT OR IGNORE INTO articles (path, title, compressed_content, raw_size)
                VALUES (?, ?, ?, ?)
            """, [(row[0], row[1], row[2], row[4]) for row in self._current_batch])
            
            # Coleta IDs e prepara FTS5
            fts_rows = []
            for row in self._current_batch:
                article_id = conn.execute(
                    "SELECT id FROM articles WHERE path = ?", (row[0],)
                ).fetchone()
                if article_id:
                    words = row[3].split()
                    summary = ' '.join(words[:300])
                    fts_rows.append((article_id[0], row[1], summary))
            
            # Batch insert no FTS5
            conn.executemany(
                "INSERT INTO articles_fts (rowid, title, summary) VALUES (?, ?, ?)",
                fts_rows
            )
            
            conn.commit()
            self._telemetry['batches'] += 1
            self._telemetry['db_write_time'] += (time.perf_counter() - t0)
            print(f"   {Fore.GREEN}✔{Style.RESET_ALL} Batch {self._telemetry['batches']}: {len(self._current_batch)} artigos.")
            self._current_batch = []
        finally:
            conn.close()

    def optimize(self):
        """Otimiza o banco após indexação."""
        # Abre conexão em modo autocommit (isolation_level=None) para permitir VACUUM
        conn = sqlite3.connect(self.db_path, isolation_level=None)
        try:
            print(f"\n{Fore.CYAN}🧹 [HADES] Otimizando FTS5 e compactando banco...{Style.RESET_ALL}")
            conn.execute("INSERT INTO articles_fts(articles_fts) VALUES('optimize')")
            conn.execute("VACUUM")
            print(f"   {Fore.GREEN}✅ Otimização concluída.{Style.RESET_ALL}")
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
        compression_ratio = (
            self._telemetry['total_compressed_bytes'] / self._telemetry['total_raw_bytes'] * 100
            if self._telemetry['total_raw_bytes'] > 0 else 0
        )
        
        print(f"\n{Fore.CYAN}📊 [TELEMETRY] HadesIndexer v8.0 (Zstd Vetorizado){Style.RESET_ALL}")
        print(f"   ├─ Dicionário Zstd: {'✅ Carregado' if self._telemetry['dict_loaded'] else '❌ Não carregado'}")
        print(f"   ├─ Artigos comprimidos: {self._telemetry['articles_compressed']:,}")
        print(f"   ├─ Total raw: {self._telemetry['total_raw_bytes'] / 1024 / 1024:.2f} MB")
        print(f"   ├─ Total comprimido: {self._telemetry['total_compressed_bytes'] / 1024 / 1024:.2f} MB")
        print(f"   ├─ Ratio: {Fore.GREEN}{compression_ratio:.1f}%{Style.RESET_ALL}")
        print(f"   ├─ Tempo de compressão: {self._telemetry['compress_time']:.2f}s")
        print(f"   ├─ Tempo de escrita DB: {self._telemetry['db_write_time']:.2f}s")
        print(f"   ├─ Pico RAM: {self._telemetry['peak_ram_mb']:.1f} MB")
        print(f"   ├─ Batches: {self._telemetry['batches']}")
        print(f"   └─ GC collections: {self._telemetry['gc_collections']}")
        
    def load_pattern_store(self, pattern_path: str = None):
        """Carrega o PatternStore para compressão por padrões."""
        from .pattern_store import PatternStore
        if pattern_path is None:
            pattern_path = str(Path(self.db_path).parent / "thoth_patterns.ptst")
        if Path(pattern_path).exists():
            self.pattern_store = PatternStore(pattern_path)
            self.use_patterns = True
            print(f"{Fore.GREEN}✅ PatternStore carregado: {Path(pattern_path).name}{Style.RESET_ALL}")
            print(f"   📐 Template: {'sim' if self.pattern_store.has_template else 'não'}")
            print(f"   🎨 CSS patterns: {self.pattern_store.css_count}")
            print(f"   📝 Line patterns: {self.pattern_store.line_count}")
        else:
            print(f"{Fore.YELLOW}⚠️  PatternStore não encontrado: {pattern_path}{Style.RESET_ALL}")

def add_article(self, path: str, title: str, clean_content: str, html_content: str = None):
    """
    Adiciona artigo ao buffer.
    Se html_content for fornecido E PatternStore ativo, comprime o HTML com padrões.
    Senão, comprime o clean_text como antes.
    """
    t0 = time.perf_counter()

    if self.use_patterns and html_content:
        # Comprime HTML com PatternStore + Zstd
        from .pattern_codec import compress as pattern_compress
        if self.dict_loaded:
            compressed = pattern_compress(html_content, self.compressor._compressor)
        else:
            import zstandard as zstd
            compressed = pattern_compress(html_content, zstd.ZstdCompressor(level=9))
        raw_size = len(html_content.encode('utf-8'))
    else:
        # Fallback: comprime clean_text
        if self.dict_loaded:
            compressed, raw_size = self.compressor.compress_text(clean_content)
        else:
            data = clean_content.encode('utf-8')
            compressed = self.compressor.compress(data)
            raw_size = len(data)

    self._telemetry['compress_time'] += (time.perf_counter() - t0)
    self._telemetry['articles_compressed'] += 1
    self._telemetry['total_raw_bytes'] += raw_size
    self._telemetry['total_compressed_bytes'] += len(compressed)

    self._current_batch.append((path, title, compressed, clean_content, raw_size))

    if len(self._current_batch) >= self.batch_size:
        self.flush_to_hades()
    if len(self._current_batch) % 500 == 0:
        self._check_memory()

