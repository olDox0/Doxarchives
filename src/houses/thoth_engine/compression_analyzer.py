# src/houses/thoth_engine/compression_analyzer.py
# -*- coding: utf-8 -*-
"""
CompressionAnalyzer — Estuda a redundância do HTML para treinar dicionários.
Compliance: PASC 6.4 (Well-Processing), ADR-002 (Zstd Dictionary).
"""
import sqlite3
import zstandard as zstd
import os
from pathlib import Path
from collections import Counter
from utils.doxcolors import Fore, Style

class CompressionAnalyzer:
    """Analisa padrões de HTML para otimizar compressão."""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.dctx = zstd.ZstdDecompressor()
        self.cctx_default = zstd.ZstdCompressor(level=9)
        
    def extract_samples(self, sample_size: int = 1000) -> list:
        """Extrai amostras de HTML do banco para análise."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute(
            "SELECT compressed_content FROM articles LIMIT ?",
            (sample_size,)
        )
        
        samples = []
        for row in cursor:
            try:
                html = self.dctx.decompress(row[0]).decode('utf-8', errors='ignore')
                samples.append(html)
            except Exception:
                continue
        
        conn.close()
        print(f"{Fore.GREEN}✅ Extraídas {len(samples)} amostras de HTML{Style.RESET_ALL}")
        return samples
    
    def analyze_patterns(self, samples: list) -> dict:
        """Identifica os padrões mais repetitivos no HTML."""
        import re
        from collections import Counter
        
        # Conta tags HTML (corrigido para pegar tags completas)
        tag_pattern = re.compile(r'<[^>]+>')
        tags = []
        for html in samples:
            tags.extend(tag_pattern.findall(html))
        
        tag_counts = Counter(tags)
        
        # Conta atributos class
        attr_pattern = re.compile(r'class="[^"]*"')
        attrs = []
        for html in samples:
            attrs.extend(attr_pattern.findall(html))
        
        attr_counts = Counter(attrs)
        
        # 🔥 NOVO: Calcula cobertura de tags vs conteúdo
        total_chars = sum(len(html) for html in samples)
        total_tag_chars = sum(len(tag) for tag in tags)
        tag_coverage = (total_tag_chars / total_chars * 100) if total_chars > 0 else 0
        content_coverage = 100 - tag_coverage
        
        avg_size = total_chars / len(samples) if samples else 0
        
        print(f"\n{Fore.CYAN}📊 Análise de Padrões HTML:{Style.RESET_ALL}")
        print(f"   📏 Tamanho médio: {avg_size:.0f} chars")
        print(f"   🏷️  Tags únicas: {len(tag_counts)}")
        print(f"   🎨 Classes CSS únicas: {len(attr_counts)}")
        
        print(f"\n{Fore.YELLOW}📈 Cobertura de Dados:{Style.RESET_ALL}")
        print(f"   🏷️  Tags HTML: {tag_coverage:.1f}% ({total_tag_chars / 1024 / 1024:.2f} MB)")
        print(f"   📝 Conteúdo: {content_coverage:.1f}% ({(total_chars - total_tag_chars) / 1024 / 1024:.2f} MB)")
        print(f"   💡 Insight: HTML tem {tag_coverage:.0f}% de overhead estrutural")
        
        print(f"\n{Fore.YELLOW}🔝 Top 10 Tags Mais Comuns:{Style.RESET_ALL}")
        for tag, count in tag_counts.most_common(10):
            print(f"   {tag[:50]:<50} {count:>8,}x")
        
        print(f"\n{Fore.YELLOW}🔝 Top 10 Classes CSS Mais Comuns:{Style.RESET_ALL}")
        for attr, count in attr_counts.most_common(10):
            print(f"   {attr[:50]:<50} {count:>8,}x")
        
        return {
            'tag_counts': tag_counts,
            'attr_counts': attr_counts,
            'avg_size': avg_size,
            'total_samples': len(samples),
            'tag_coverage': tag_coverage,
            'content_coverage': content_coverage
        }

    
    def test_compression_ratios(self, samples: list) -> dict:
        """Testa compressão com diferentes estratégias."""
        # Compressão padrão (sem dicionário)
        default_sizes = []
        for html in samples:
            compressed = self.cctx_default.compress(html.encode('utf-8'))
            default_sizes.append(len(compressed))
        
        avg_original = sum(len(html) for html in samples) / len(samples)
        avg_default = sum(default_sizes) / len(default_sizes)
        ratio_default = (avg_default / avg_original * 100) if avg_original > 0 else 0
        
        print(f"\n{Fore.CYAN}📊 Teste de Compressão (sem dicionário):{Style.RESET_ALL}")
        print(f"   📦 Original médio: {avg_original:.0f} bytes")
        print(f"   🗜️  Comprimido médio: {avg_default:.0f} bytes")
        print(f"   📊 Ratio: {ratio_default:.1f}%")
        print(f"   💰 Economia: {100 - ratio_default:.1f}%")
        
        return {
            'avg_original': avg_original,
            'avg_compressed_default': avg_default,
            'ratio_default': ratio_default
        }

def main():
    import click
    
    @click.command()
    @click.option('--db', default='data/thoth.db', help='Banco de dados.')
    @click.option('--samples', default=1000, help='Número de amostras.')
    def analyze(db, samples):
        """🔬 [ANALYZE] Analisa padrões de HTML para otimizar compressão."""
        analyzer = CompressionAnalyzer(db)
        
        print(f"{Fore.CYAN}🔬 [ANALYZE] Iniciando análise de compressão...{Style.RESET_ALL}")
        print(f"   📦 Banco: {db}")
        print(f"   📊 Amostras: {samples}")
        
        # Extrai amostras
        html_samples = analyzer.extract_samples(samples)
        
        if not html_samples:
            print(f"{Fore.RED}❌ Nenhuma amostra extraída.{Style.RESET_ALL}")
            return
        
        # Analisa padrões
        patterns = analyzer.analyze_patterns(html_samples)
        
        # Testa compressão
        ratios = analyzer.test_compression_ratios(html_samples)
        
        print(f"\n{Fore.GREEN}✅ Análise concluída!{Style.RESET_ALL}")
        print(f"   💡 Próximo passo: Treinar dicionário Zstd com essas amostras.")
        print(f"   💡 Use: thotharch train-dictionary --db {db}")
    
    analyze()

if __name__ == "__main__":
    main()