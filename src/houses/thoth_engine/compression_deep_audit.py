# src/houses/thoth_engine/compression_deep_audit.py
# -*- coding: utf-8 -*-
"""
Compression Deep Audit — Dissecção do HTML por Tipo de Conteúdo.
Identifica exatamente O QUE está escapando da compressão e POR QUÊ.
"""
import re
import zstandard as zstd
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass, field
from typing import List, Dict, Tuple
from utils.doxcolors import Fore, Style


@dataclass
class ContentCategory:
    """Categoria de conteúdo HTML."""
    name: str
    description: str
    pattern: str  # regex para extrair
    original_bytes: int = 0
    compressed_bytes: int = 0
    count: int = 0
    samples: List[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return (self.compressed_bytes / self.original_bytes * 100) if self.original_bytes > 0 else 0

    @property
    def savings(self) -> float:
        return 100 - self.ratio


class CompressionDeepAudit:
    """Dissecção do HTML por tipo de conteúdo."""

    # Categorias de conteúdo HTML (ordem importa: mais específico primeiro)
    CATEGORIES = [
        ContentCategory(
            name="CSS_INLINE",
            description="Blocos <style> com CSS de templates",
            pattern=r'<style[^>]*>.*?</style>'
        ),
        ContentCategory(
            name="JS_INLINE",
            description="Blocos <script> com JavaScript",
            pattern=r'<script[^>]*>.*?</script>'
        ),
        ContentCategory(
            name="HTML_HEAD",
            description="Meta tags, links, title (<head>)",
            pattern=r'<head>.*?</head>'
        ),
        ContentCategory(
            name="NAV_HEADER",
            description="Navegação, header, search box",
            pattern=r'<div class="vector-header-container">.*?</header>\s*</div>'
        ),
        ContentCategory(
            name="NAV_SIDEBAR",
            description="Sidebar, menu lateral, TOC",
            pattern=r'<nav id="mw-panel".*?</nav>'
        ),
        ContentCategory(
            name="FOOTER",
            description="Footer, copyright, links legais",
            pattern=r'<footer id="footer".*?</footer>'
        ),
        ContentCategory(
            name="STICKY_HEADER",
            description="Sticky header (barra fixa)",
            pattern=r'<div class="vector-header-container vector-sticky-header-container.*?</div>\s*</div>\s*</div>'
        ),
        ContentCategory(
            name="INFOBOX",
            description="Infobox (tabela lateral do artigo)",
            pattern=r'<table class="infobox[^"]*".*?</table>'
        ),
        ContentCategory(
            name="NAVBOX",
            description="Navbox (tabela de navegação no final)",
            pattern=r'<table class="navbox[^"]*".*?</table>'
        ),
        ContentCategory(
            name="REFERENCES",
            description="Seção de referências/bibliografia",
            pattern=r'<div class="reflist[^"]*".*?</div>\s*</div>'
        ),
        ContentCategory(
            name="CATEGORIES",
            description="Links de categoria no final",
            pattern=r'<div id="catlinks".*?</div>\s*</div>\s*</div>'
        ),
        ContentCategory(
            name="PROSE",
            description="Prosa do artigo (parágrafos <p>)",
            pattern=r'<p>.*?</p>'
        ),
        ContentCategory(
            name="HEADINGS",
            description="Títulos de seção (<h2>, <h3>)",
            pattern=r'<h[2-6][^>]*>.*?</h[2-6]>'
        ),
        ContentCategory(
            name="LISTS",
            description="Listas (<ul>, <ol>)",
            pattern=r'<[uo]l[^>]*>.*?</[uo]l>'
        ),
        ContentCategory(
            name="TABLES_DATA",
            description="Tabelas de dados (não infobox/navbox)",
            pattern=r'<table(?! class="(?:infobox|navbox))[^>]*>.*?</table>'
        ),
        ContentCategory(
            name="COMMENTS",
            description="Comentários HTML (<!-- -->)",
            pattern=r'<!--.*?-->'
        ),
    ]

    def __init__(self, dict_path: str = None):
        self.dict_path = dict_path
        self.cctx_plain = zstd.ZstdCompressor(level=9)
        self.cctx_dict = None
        if dict_path and Path(dict_path).exists():
            with open(dict_path, 'rb') as f:
                dict_data = zstd.ZstdCompressionDict(f.read())
            self.cctx_dict = zstd.ZstdCompressor(level=9, dict_data=dict_data)

    def analyze(self, html_texts: List[str], verbose: bool = True) -> Dict:
        """Dissecção completa do HTML por categoria."""
        if verbose:
            print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
            print(f"{Fore.WHITE}🔬 DEEP COMPRESSION AUDIT — Dissecção por Tipo de Conteúdo{Style.RESET_ALL}")
            print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
            print(f"\n   📊 Artigos analisados: {len(html_texts)}")

        # Reset categorias
        for cat in self.CATEGORIES:
            cat.original_bytes = 0
            cat.compressed_bytes = 0
            cat.count = 0
            cat.samples = []

        total_original = 0
        total_classified = 0
        unclassified_bytes = 0

        for html in html_texts:
            html_bytes = html.encode('utf-8')
            total_original += len(html_bytes)

            # Extrai cada categoria
            classified_positions = set()

            for cat in self.CATEGORIES:
                try:
                    matches = re.findall(cat.pattern, html, re.DOTALL | re.IGNORECASE)
                    for match in matches:
                        match_bytes = match.encode('utf-8')
                        cat.original_bytes += len(match_bytes)
                        cat.count += 1

                        # Comprime
                        compressed = self.cctx_plain.compress(match_bytes)
                        cat.compressed_bytes += len(compressed)

                        # Guarda amostra
                        if len(cat.samples) < 2:
                            cat.samples.append(match[:120])

                        # Marca posições classificadas
                        start = html.find(match)
                        if start >= 0:
                            for i in range(start, min(start + len(match), len(html))):
                                classified_positions.add(i)
                except Exception:
                    continue

            total_classified += len(classified_positions)
            unclassified_bytes += len(html) - len(classified_positions)

        # Comprime o total para comparação
        all_combined = '\n'.join(html_texts)
        all_bytes = all_combined.encode('utf-8')
        all_plain = self.cctx_plain.compress(all_bytes)
        all_dict = self.cctx_dict.compress(all_bytes) if self.cctx_dict else all_plain

        # Imprime relatório
        if verbose:
            self._print_report(total_original, all_bytes, all_plain, all_dict, unclassified_bytes)

        return {
            'total_original': total_original,
            'categories': [
                {
                    'name': cat.name,
                    'original': cat.original_bytes,
                    'compressed': cat.compressed_bytes,
                    'ratio': cat.ratio,
                    'savings': cat.savings,
                    'count': cat.count
                }
                for cat in self.CATEGORIES
            ],
            'unclassified_bytes': unclassified_bytes
        }

    def _print_report(self, total_original, all_bytes, all_plain, all_dict, unclassified):
        """Imprime relatório detalhado."""
        # Ordena por tamanho original (maior primeiro)
        sorted_cats = sorted(self.CATEGORIES, key=lambda c: c.original_bytes, reverse=True)

        print(f"\n{Fore.YELLOW}📊 DISSECÇÃO POR TIPO DE CONTEÚDO:{Style.RESET_ALL}")
        print(f"   {'Categoria':<18} {'Original':>10} {'Comprimido':>10} {'Ratio':>7} {'Economia':>8} {'Qtd':>6}")
        print(f"   {'─' * 65}")

        for cat in sorted_cats:
            if cat.original_bytes == 0:
                continue

            pct_of_total = cat.original_bytes / total_original * 100
            color = Fore.GREEN if cat.savings > 70 else (Fore.YELLOW if cat.savings > 40 else Fore.RED)

            print(f"   {cat.name:<18} {cat.original_bytes/1024:>8.1f}KB "
                  f"{cat.compressed_bytes/1024:>8.1f}KB "
                  f"{color}{cat.ratio:>5.1f}%{Style.RESET_ALL} "
                  f"{cat.savings:>6.1f}% "
                  f"{cat.count:>5}")

        print(f"   {'─' * 65}")
        print(f"   {'TOTAL CLASSIFICADO':<18} {sum(c.original_bytes for c in self.CATEGORIES)/1024:>8.1f}KB")
        print(f"   {'NÃO CLASSIFICADO':<18} {unclassified/1024:>8.1f}KB")

        # Análise do que está ESCAPANDO
        print(f"\n{Fore.YELLOW}🔍 O QUE ESTÁ ESCAPANDO DA COMPRESSÃO:{Style.RESET_ALL}")

        # Categorias com ratio > 30% (má compressão)
        bad_cats = [c for c in sorted_cats if c.ratio > 30 and c.original_bytes > 1024]
        if bad_cats:
            print(f"\n   {Fore.RED}🔴 Categorias com compressão RUIM (ratio > 30%):{Style.RESET_ALL}")
            for cat in bad_cats:
                print(f"      • {cat.name}: {cat.ratio:.1f}% ratio "
                      f"({cat.original_bytes/1024:.1f}KB → {cat.compressed_bytes/1024:.1f}KB)")
                if cat.samples:
                    print(f"        Amostra: {cat.samples[0][:80]}...")
        else:
            print(f"   {Fore.GREEN}✅ Todas as categorias comprimem bem (< 30% ratio){Style.RESET_ALL}")

        # Categorias com ratio < 10% (ótima compressão)
        good_cats = [c for c in sorted_cats if c.ratio < 10 and c.original_bytes > 1024]
        if good_cats:
            print(f"\n   {Fore.GREEN}🟢 Categorias com compressão EXCELENTE (ratio < 10%):{Style.RESET_ALL}")
            for cat in good_cats:
                print(f"      • {cat.name}: {cat.ratio:.1f}% ratio "
                      f"({cat.original_bytes/1024:.1f}KB → {cat.compressed_bytes/1024:.1f}KB)")

        # Onde está o maior volume?
        print(f"\n{Fore.YELLOW}📦 ONDE ESTÁ O MAIOR VOLUME:{Style.RESET_ALL}")
        top3 = sorted_cats[:3]
        for i, cat in enumerate(top3, 1):
            pct = cat.original_bytes / total_original * 100
            print(f"   {i}. {cat.name}: {cat.original_bytes/1024:.1f}KB ({pct:.1f}% do total)")

        # Recomendações
        print(f"\n{Fore.GREEN}💡 RECOMENDAÇÕES:{Style.RESET_ALL}")

        css_cat = next((c for c in self.CATEGORIES if c.name == "CSS_INLINE"), None)
        if css_cat and css_cat.original_bytes > 10000:
            print(f"   🔸 CSS Inline ({css_cat.original_bytes/1024:.1f}KB):")
            print(f"      → Extrair para arquivo CSS separado (1x por ZIM)")
            print(f"      → Economia estimada: {(css_cat.original_bytes - css_cat.compressed_bytes)/1024:.1f}KB")

        js_cat = next((c for c in self.CATEGORIES if c.name == "JS_INLINE"), None)
        if js_cat and js_cat.original_bytes > 5000:
            print(f"   🔸 JS Inline ({js_cat.original_bytes/1024:.1f}KB):")
            print(f"      → Remover completamente (não necessário para leitura offline)")
            print(f"      → Economia estimada: {js_cat.original_bytes/1024:.1f}KB")

        comments_cat = next((c for c in self.CATEGORIES if c.name == "COMMENTS"), None)
        if comments_cat and comments_cat.original_bytes > 1000:
            print(f"   🔸 Comentários HTML ({comments_cat.original_bytes/1024:.1f}KB):")
            print(f"      → Remover completamente (zero valor para leitura)")
            print(f"      → Economia estimada: {comments_cat.original_bytes/1024:.1f}KB")

        nav_cats = [c for c in self.CATEGORIES if c.name.startswith("NAV_") or c.name == "STICKY_HEADER"]
        nav_total = sum(c.original_bytes for c in nav_cats)
        if nav_total > 10000:
            print(f"   🔸 Navegação ({nav_total/1024:.1f}KB):")
            print(f"      → Já está no skeleton, mas verificar se há duplicação")

        print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")