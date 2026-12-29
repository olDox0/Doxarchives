# src/houses/thoth_engine/strap_pipeline.py
# -*- coding: utf-8 -*-
"""
SAP/Strap Processing Engine v2.1 (Industrial Belt + Kiwix Integration).
Arquitetura de Correia com Workers Independentes, Backpressure (Freio) e Pitstop (Supervisor).
"""
import asyncio
import time
from pathlib import Path
from .processor import strip_html_py
from utils.doxcolors import Fore, Style
from .telemetry_collector import TelemetryCollector

# 🛡️ Configurações da Correia
MAX_QUEUE_SIZE = 500       # Limite de itens na esteira (Aplica o Freio)
PITSTOP_INTERVAL = 5000    # A cada X artigos, o Indexer faz um Pitstop de escrita

class StrapPipeline:
    def __init__(self, zim_path: str, db_path: str, use_kiwix: bool = True, dict_path: str = None, batch_size: int = PITSTOP_INTERVAL):
#    def __init__(self, zim_path: str, db_path: str, use_kiwix: bool = True):
        self.zim_path = zim_path
        self.db_path = db_path
        self.use_kiwix = use_kiwix
        self.dict_path = dict_path
        if batch_size < 1:
            raise ValueError('batch_size deve ser >= 1')
        self.batch_size = batch_size
        self.telemetry = TelemetryCollector("data/telemetry.json")
        
        # 🏭 As Esteiras (Queues com Backpressure)
        self.queue_raw = asyncio.Queue(maxsize=MAX_QUEUE_SIZE)
        self.queue_clean = asyncio.Queue(maxsize=MAX_QUEUE_SIZE)
        
        # 🛡️ O Acelerador Nativo (Sotéria Integrada)
        from .processor import NativeAccelerator
        self.accel = NativeAccelerator()
        
        self.stats = {'extracted': 0, 'processed': 0, 'indexed': 0, 'pitstops': 0}

    async def extractor_worker(self):
        """Estágio 1: Extração com fallback automático."""
        extractor = None
        
        # Tenta Kiwix primeiro
        if self.use_kiwix:
            try:
                from .extractor_kiwix import KiwixExtractor
                with KiwixExtractor(self.zim_path) as extractor:
                    for article in extractor.yield_articles():
                        await self.queue_raw.put(article)
                        self.stats['extracted'] += 1
                        self.telemetry.update_stats(extracted=1)  # 🆕
                        if self.stats['extracted'] % 1000 == 0:
                            print(f"   {Fore.CYAN}⚡ Extração: {self.stats['extracted']} artigos...{Style.RESET_ALL}")
            except FileNotFoundError as e:
                print(f"{Fore.YELLOW}⚠️  Kiwix não disponível: {e}{Style.RESET_ALL}")
                print(f"{Fore.CYAN}🔄 Ativando fallback para Parser Nativo...{Style.RESET_ALL}")
                self.use_kiwix = False  # Força fallback
        
        # Fallback para Parser Nativo
        if not self.use_kiwix:
            from .extractor import ZIMExtractor
            extractor = ZIMExtractor(self.zim_path)
            for article in extractor.yield_articles():
                await self.queue_raw.put(article)
                self.stats['extracted'] += 1
                if self.stats['extracted'] % 1000 == 0:
                    print(f"   {Fore.CYAN}⚡ Extração (Nativa): {self.stats['extracted']} artigos...{Style.RESET_ALL}")
        
        await self.queue_raw.put(None)

    async def processor_worker(self):
        """Estágio 2: Processamento Nativo (C)."""
        while True:
            article = await self.queue_raw.get()
            if article is None:
                await self.queue_clean.put(None)
                break

            html = article.get('html', '')
            clean_text = strip_html_py(html)
            article['clean_text'] = clean_text
            # NÃO deleta mais o HTML — necessário para PatternStore
            # if 'html' in article:
            #     del article['html']

            await self.queue_clean.put(article)
            self.queue_raw.task_done()
            self.stats['processed'] += 1
            self.telemetry.update_stats(processed=1)

    async def indexer_worker(self):
        from .hades_indexer_v8 import HadesIndexerV8 as HadesIndexer
        indexer = HadesIndexer(self.db_path, dict_path=self.dict_path, batch_size=self.batch_size)
        indexer.load_pattern_store()  # ← ADICIONE ESTA LINHA

        while True:
            article = await self.queue_clean.get()
            if article is None:
                break

            indexer.add_article(
                article.get('path', 'unknown'),
                article.get('title', 'Untitled'),
                article['clean_text'],
                html_content=article.get('html')  # ← OK agora
            )
            self.queue_clean.task_done()
            self.stats['indexed'] += 1
            self.telemetry.update_stats(indexed=1)

            if self.stats['indexed'] % self.batch_size == 0:
                print(f"   🛑 [PITSTOP] Sincronizando Hades ({self.stats['indexed']} itens)...")
                indexer.flush_to_hades()
                self.stats['pitstops'] += 1

        indexer.flush_to_hades()
        indexer.optimize()

    async def run(self, live_diagnostics: bool = True):
        """Orquestra a Correia Industrial com monitor opcional."""
        engine_type = "Kiwix (zimdump)" if self.use_kiwix else "Parser Nativo (C/Python)"
        print(f"{Fore.CYAN}🚀 Iniciando Correia SAP/Strap v2.1 [Engine: {engine_type}]...{Style.RESET_ALL}")
        start_time = time.perf_counter()
        
        # 🦅 Inicia o Horus Eye (Monitor em Tempo Real)
        monitor = None
        if live_diagnostics:
            from .live_diagnostics import LiveDiagnostics
            zim_size_mb = Path(self.zim_path).stat().st_size / (1024 * 1024)
            monitor = LiveDiagnostics(self, self.db_path, zim_size_mb)
            # Pula algumas linhas para o dashboard ter espaço
            print("\n" * 12)
            monitor.start()
        
        try:
            with self.telemetry:
                tasks = [
                    asyncio.create_task(self.extractor_worker()),
                    asyncio.create_task(self.processor_worker()),
                    asyncio.create_task(self.indexer_worker())
                ]
                await asyncio.gather(*tasks)
        finally:
            # Para o monitor e imprime relatório final
            if monitor:
                monitor.stop()
        
        elapsed = time.perf_counter() - start_time
        print(f"\n{Fore.GREEN}✅ Correia Desligada com Sucesso!{Style.RESET_ALL}")
        print(f"   📊 Extraídos: {self.stats['extracted']} | Processados: {self.stats['processed']} | Indexados: {self.stats['indexed']}")
        print(f"   🛑 Pitstops de Escrita: {self.stats['pitstops']}")
        print(f"   ⏱️  Tempo Total: {elapsed:.2f}s")
