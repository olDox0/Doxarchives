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
        import os
        
        # Limpeza PASC 8.20
        if os.path.exists(self.db_path):
            try: os.remove(self.db_path)
            except: pass

        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE IF NOT EXISTS articles (id INTEGER PRIMARY KEY, title TEXT, prose BLOB)")
        
        cctx = zstd.ZstdCompressor(level=9)
        batch = []
        
        while True:
            item = self.q_processed.get()
            if item is None: break
            
            compressed_prose = cctx.compress(item['prose'].encode('utf-8', 'ignore'))
            batch.append((item['title'], compressed_prose))
            
            if len(batch) >= self.batch_size:
                # INSERT correto para 3 colunas (id=null para auto-incremento)
                conn.executemany("INSERT INTO articles (title, prose) VALUES (?, ?)", batch)
                conn.commit()
                self.processed_count += len(batch)
                batch = []
            self.q_processed.task_done()

        if batch:
            conn.executemany("INSERT INTO articles (title, prose) VALUES (?, ?)", batch)
            conn.commit()
            self.processed_count += len(batch)
        
        conn.close()