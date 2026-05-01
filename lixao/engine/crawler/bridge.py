# engine/crawler/bridge.py
class CrawlerBridge:
    def __init__(self, provider="searxng"):
        self.provider = provider

    def fetch(self, query):
        """Chama o provedor externo e retorna Documentos limpos."""
        # TODO: Implementar requests para API escolhida
        return {"query": query, "results": []}