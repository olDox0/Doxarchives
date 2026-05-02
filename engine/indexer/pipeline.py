# -*- coding: utf-8 -*-
# engine/indexer/pipeline.py
"""
DataPipeline — The Nexus Assembly Line.
Orchestrates Extraction, Processing, and Storage.
Compliance: PASC 6.4, PASC 8.9, PASC 8.14.
"""
import threading
import queue
import time
from pathlib import Path
import os
from utils.doxcolors import ProgressBar, Fore
from tools.processing_utils import PerformanceMonitor

class DataPipeline:
    """
    Manages a 3-stage pipeline to process ZIM data into the Knowledge Base.
    Stage 1: Extraction (IO-Bound)
    Stage 2: Processing (CPU-Bound)
    Stage 3: Storage (IO/Disk-Bound)
    """

    def __init__(self, zim_path, db_path, batch_size=100):
        self.zim_path = zim_path
        self.db_path = db_path
        self.batch_size = batch_size
        self.q_extracted = queue.Queue(maxsize=50)
        self.q_processed = queue.Queue(maxsize=50)
        self.stop_event = threading.Event()
        self.processed_count = 0
        
        from engine.indexer.zim_reader import SafeZimReader
        with SafeZimReader(zim_path) as r:
            self.total_work = r.article_count

    def run(self):
        if os.path.exists(self.db_path): os.remove(self.db_path)
        
        t_ext = threading.Thread(target=self._stage_extraction, daemon=True)
        t_proc = threading.Thread(target=self._stage_processing, daemon=True)
        t_stor = threading.Thread(target=self._stage_storage, daemon=True)
        
        pbar = ProgressBar(self.total_work, label="Nexus Index")
        t_ext.start(); t_proc.start(); t_stor.start()

        # Loop de feedback leve
        while t_stor.is_alive():
            time.sleep(0.1)
            pbar.update(self.processed_count % self.total_work) 

        print(f"\n{Fore.SUCCESS}✅ Finalizado. Artigos: {self.processed_count}")

    def _stage_extraction(self):
        """Stage 1: Read raw clusters from ZIM (PASC 1.2)."""
        from engine.indexer.zim_reader import SafeZimReader
        
        with SafeZimReader(self.zim_path) as reader:
            for article in reader.iter_articles():
                if self.stop_event.is_set():
                    break
                self.q_extracted.put(article)
        
        self.q_extracted.put(None) # End of Signal

    def _stage_processing(self):
        """Stage 2: Clean HTML and Extract Code (PASC 6.4)."""
        from engine.processor.text_utils import clean_html_prose, extract_code_blobs, create_search_tokens
        
        while True:
            item = self.q_extracted.get()
            if item is None:
                break
            
            # Heavy lifting here (Well-Loops - PASC 6.9)
            item['prose'] = clean_html_prose(item['html'])
            item['code_snippets'] = extract_code_blobs(item['html'])
            item['tokens'] = create_search_tokens(item['prose'])
            
            # Remove original heavy HTML to save queue memory (PASC 6.14)
            del item['html']
            
            self.q_processed.put(item)
            self.q_extracted.task_done()
            
        self.q_processed.put(None)

    def _stage_storage(self):
        import sqlite3
        import zstandard as zstd
        
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        
        # Tabela de Prosa
        conn.execute("CREATE TABLE IF NOT EXISTS articles (id INTEGER PRIMARY KEY, title TEXT, prose BLOB)")
        
        # NOVA: Tabela de Snippets (PASC 8.13)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS code_snippets (
                id INTEGER PRIMARY KEY,
                article_id INTEGER,
                language TEXT,
                snippet BLOB,
                FOREIGN KEY(article_id) REFERENCES articles(id)
            )
        """)
        
        cctx = zstd.ZstdCompressor(level=9)
        
        while True:
            item = self.q_processed.get()
            if item is None: break
            
            # 1. Salva Artigo
            compressed_prose = cctx.compress(item['prose'].encode('utf-8', 'ignore'))
            cursor = conn.execute("INSERT INTO articles (title, prose) VALUES (?, ?)", 
                                (item['title'], compressed_prose))
            article_id = cursor.lastrowid
            
            # 2. Salva Snippets de Código detectados (PASC 6.13)
            for snip in item['code_snippets']:
                compressed_code = cctx.compress(snip['code'].encode('utf-8', 'ignore'))
                conn.execute("INSERT INTO code_snippets (article_id, language, snippet) VALUES (?, ?, ?)",
                            (article_id, snip['lang'], compressed_code))
            
            if self.processed_count % self.batch_size == 0:
                conn.commit()
            
            self.processed_count += 1
            self.q_processed.task_done()

        conn.commit()
        conn.close()