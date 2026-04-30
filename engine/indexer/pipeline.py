# -*- coding: utf-8 -*-
import threading, queue, sqlite3, time, zstandard as zstd, gc, os
from pathlib import Path
from engine.processor.native_helper import accel
from engine.indexer.zim_reader import SafeZimReader
from engine.indexer.inverted import InvertedIndexBuilder
from utils.doxcolors import Fore

class DataPipeline:
    def __init__(self, commit_batch=1000):
        self.batch_size = commit_batch
        self.db_path = "data/knowledge.db"
        self.index_dir = "data/index"
        self.q_storage = queue.Queue(maxsize=30) 
        self.count = 0
        self.inv_builder = InvertedIndexBuilder()
        self.stop_event = threading.Event()

    def _init_db(self):
        """Inicializa o banco com PRAGMAs de performance para Celeron."""
        Path("data").mkdir(exist_ok=True)
        if os.path.exists(self.db_path): os.remove(self.db_path)
        
        conn = sqlite3.connect(self.db_path)
        # Modo Industrial: Zero latência de confirmação de disco
        conn.execute("PRAGMA journal_mode=OFF")
        conn.execute("PRAGMA synchronous=OFF")
        conn.execute("PRAGMA cache_size=-5000") # Reserva 5MB RAM para cache
        
        conn.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, title TEXT, path TEXT, body BLOB)")
        conn.execute("""
            CREATE TABLE code_snippets (
                id INTEGER PRIMARY KEY, article_id INTEGER, 
                language TEXT, description TEXT, snippet BLOB)
        """)
        conn.close()

    def run(self, zim_path):
        print(f"{Fore.PRIMARY}🚀 Doxarchive | Nexus Dual-Core Pipeline V4")
        self._init_db()
        
        # Thread Core 0: Extração e C-Accel
        t_worker = threading.Thread(target=self._stage_worker, args=(zim_path,), daemon=True)
        t_worker.start()

        db = sqlite3.connect(self.db_path)
        cursor = db.cursor()
        cctx = zstd.ZstdCompressor(level=1)
        start_time = time.time()

        try:
            while True:
                try:
                    item = self.q_storage.get(timeout=2.0)
                except queue.Empty:
                    if not t_worker.is_alive(): break
                    continue

                if item is None: break
                
                self.count += 1
                # [CORE 1] Escrita e Indexação
                cursor.execute("INSERT INTO articles (title, path, body) VALUES (?, ?, ?)", 
                               (item['title'], item['path'], cctx.compress(item['prose'].encode('utf-8'))))
                art_id = cursor.lastrowid
                
                for s in item['snips']:
                    cursor.execute("INSERT INTO code_snippets (article_id, language, description, snippet) VALUES (?,?,?,?)",
                                   (art_id, s['lang'], s['desc'], cctx.compress(s['code'].encode('utf-8'))))
                
                self.inv_builder.add_document(art_id, item['tokens'])

                if self.count % 500 == 0:
                    print(f"\r   📊 [NEXUS] Indexando: {self.count} blocos...", end="", flush=True)
                    db.commit()
                    gc.collect()
                    
                if self.count == 0:
                    print(f"\n[!] AVISO: Nenhum artigo foi processado. Verifique o Namespace do arquivo ZIM.")
        except KeyboardInterrupt:
            self.stop_event.set()
            print(f"\n{Fore.WARNING}🛑 Parada forçada.")

        db.commit()
        print(f"\n{Fore.GREEN}💾 Consolidando Índice Binário...")
        self.inv_builder.write(Path(self.index_dir))
        db.close()
        print(f"{Fore.SUCCESS}✅ Concluído em {time.time()-start_time:.1f}s")

    def _stage_worker(self, path):
        import traceback
        try:
            reader = SafeZimReader(path)
            it = reader.iter_articles()
            print(f"   [NEXUS] Worker iniciado. Aguardando artigos...")
            
            count_processed = 0
            while not self.stop_event.is_set():
                try:
                    art = next(it)
                    # TESTE DE SANIDADE: Antes de chamar a DLL, vamos ver se temos HTML
                    if not art or 'html' not in art:
                        continue
                        
                    # Ponto provável de Crash (DLL)
                    prose, codes = accel.process_ultra_v5(art['html'])
                    
                    snips = []
                    # ... (resto do código de snips igual)
                    
                    self.q_storage.put({
                        'title': art['title'], 'path': art['path'],
                        'prose': prose, 'snips': snips,
                        'tokens': prose.lower().split()
                    })
                    count_processed += 1
                    
                except StopIteration:
                    print(f"\n   [NEXUS] Fim do arquivo ZIM alcançado ({count_processed} artigos).")
                    break
                except Exception as e:
                    print(f"\n[!!!] ERRO NO ARTIGO {count_processed}: {e}")
                    traceback.print_exc()
                    continue # Tenta o próximo
                    
        except Exception as e:
            print(f"\n[FATAL] Erro ao abrir ZIM ou iniciar Worker: {e}")
            traceback.print_exc()
        
        self.q_storage.put(None)