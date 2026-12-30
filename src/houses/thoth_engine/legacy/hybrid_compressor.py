# src/houses/thoth_engine/hybrid_compressor.py
# -*- coding: utf-8 -*-
"""
Hybrid Compressor — Pipeline de Compressão em Camadas.
Aplica todas as estratégias sequencialmente e mede o ganho total.
"""
import zstandard as zstd
from pathlib import Path
from typing import Tuple
from utils.doxcolors import Fore, Style


class HybridCompressor:
    """Compressor híbrido com múltiplas camadas."""
    
    def __init__(self, line_dict_path: str = None, fuzzy_dict_path: str = None, zstd_dict_path: str = None):
        self.line_dict = None
        self.fuzzy_dict = None
        self.cctx = None
        self.dctx = None
        
        # Carrega Line Dictionary
        if line_dict_path and Path(line_dict_path).exists():
            from .line_dictionary import LineDictionary
            self.line_dict = LineDictionary(min_articles=2)
            self.line_dict.load(line_dict_path)
        
        # Carrega Fuzzy Dictionary
        if fuzzy_dict_path and Path(fuzzy_dict_path).exists():
            from .fuzzy_line_dict import FuzzyLineDictionary
            self.fuzzy_dict = FuzzyLineDictionary(min_frequency=2)
            self.fuzzy_dict.load(fuzzy_dict_path)
        
        # Carrega Zstd Dictionary
        if zstd_dict_path and Path(zstd_dict_path).exists():
            with open(zstd_dict_path, 'rb') as f:
                dict_data = zstd.ZstdCompressionDict(f.read())
            self.cctx = zstd.ZstdCompressor(level=9, dict_data=dict_data)
            self.dctx = zstd.ZstdDecompressor(dict_data=dict_data)
        else:
            self.cctx = zstd.ZstdCompressor(level=9)
            self.dctx = zstd.ZstdDecompressor()
    
    def compress(self, html: str, verbose: bool = True) -> Tuple[bytes, dict]:
        """
        Comprime HTML aplicando todas as camadas.
        Retorna (bytes_comprimidos, métricas).
        """
        metrics = {
            'original_size': len(html.encode('utf-8')),
            'stages': []
        }
        
        current = html
        
        # Camada 1: Line Dictionary (linhas exatas)
        if self.line_dict:
            encoded, saved = self.line_dict.encode_html(current)
            metrics['stages'].append({
                'name': 'Line Dictionary',
                'before': len(current.encode('utf-8')),
                'after': len(encoded.encode('utf-8')),
                'saved': saved
            })
            current = encoded
        
        # Camada 2: Fuzzy Dictionary (linhas similares)
        if self.fuzzy_dict:
            encoded, saved = self.fuzzy_dict.encode_html(current)
            metrics['stages'].append({
                'name': 'Fuzzy Dictionary',
                'before': len(current.encode('utf-8')),
                'after': len(encoded.encode('utf-8')),
                'saved': saved
            })
            current = encoded
        
        # Camada 3: Zstd (compressão final)
        compressed = self.cctx.compress(current.encode('utf-8'))
        metrics['stages'].append({
            'name': 'Zstd Compressão',
            'before': len(current.encode('utf-8')),
            'after': len(compressed),
            'saved': len(current.encode('utf-8')) - len(compressed)
        })
        
        metrics['final_size'] = len(compressed)
        metrics['total_saved'] = metrics['original_size'] - metrics['final_size']
        metrics['compression_ratio'] = metrics['final_size'] / metrics['original_size'] * 100
        
        if verbose:
            self._print_metrics(metrics)
        
        return compressed, metrics
    
    def decompress(self, compressed: bytes) -> str:
        """Descomprime aplicando as camadas na ordem reversa."""
        # Camada 3: Zstd
        decoded = self.dctx.decompress(compressed).decode('utf-8')
        
        # Camada 2: Fuzzy Dictionary
        if self.fuzzy_dict:
            decoded = self.fuzzy_dict.decode_html(decoded)
        
        # Camada 1: Line Dictionary
        if self.line_dict:
            decoded = self.line_dict.decode_html(decoded)
        
        return decoded
    
    def _print_metrics(self, metrics: dict):
        """Imprime métricas de compressão."""
        print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🧅 COMPRESSÃO HÍBRIDA — Camadas Sequenciais{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
        
        print(f"\n{Fore.YELLOW}📊 CAMADAS APLICADAS:{Style.RESET_ALL}")
        print(f"   {'Camada':<25} {'Antes':>10} {'Depois':>10} {'Economia':>10} {'%':>6}")
        print(f"   {'-' * 65}")
        
        for stage in metrics['stages']:
            pct = stage['saved'] / stage['before'] * 100 if stage['before'] > 0 else 0
            print(f"   {stage['name']:<25} "
                  f"{stage['before']/1024:>8.1f}KB "
                  f"{stage['after']/1024:>8.1f}KB "
                  f"{stage['saved']/1024:>8.1f}KB "
                  f"{pct:>5.1f}%")
        
        print(f"   {'-' * 65}")
        
        total_pct = metrics['total_saved'] / metrics['original_size'] * 100
        print(f"\n{Fore.GREEN}{'═' * 70}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🏆 RESULTADO FINAL:{Style.RESET_ALL}")
        print(f"{Fore.GREEN}{'═' * 70}{Style.RESET_ALL}")
        print(f"   📦 Original         : {metrics['original_size']/1024:>8.1f} KB")
        print(f"   🗜️  Comprimido       : {metrics['final_size']/1024:>8.1f} KB")
        print(f"   💰 Economia total   : {metrics['total_saved']/1024:>8.1f} KB")
        print(f"   📊 Ratio final      : {Fore.GREEN}{metrics['compression_ratio']:.1f}%{Style.RESET_ALL}")
        print(f"   🚀 Redução total    : {Fore.GREEN}{total_pct:.1f}%{Style.RESET_ALL}")