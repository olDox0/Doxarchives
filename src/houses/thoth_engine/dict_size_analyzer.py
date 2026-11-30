# src/houses/thoth_engine/dict_size_analyzer.py
# -*- coding: utf-8 -*-
"""
Dict Size Analyzer — Encontra o tamanho ótimo de dicionário.
O dicionário precisa "se pagar": o ganho em compressão deve
superar o custo do próprio dicionário em disco.

Fórmula de break-even:
  ganho_total = (ratio_sem_dict - ratio_com_dict) * tamanho_conteudo
  custo_dict = tamanho_do_dicionario
  dict_se_paga_se: ganho_total > custo_dict * fator_seguranca
"""
import zstandard as zstd
from pathlib import Path
from typing import List, Tuple
from utils.doxcolors import Fore, Style


class DictSizeAnalyzer:
    """Analisa o tamanho ótimo de dicionário para um corpus."""

    # Tamanhos candidatos em KB
    CANDIDATE_SIZES_KB = [50, 110, 220, 440, 880, 1760]

    def __init__(self, samples: List[bytes]):
        self.samples = samples
        self.total_content_bytes = sum(len(s) for s in samples)

    def analyze(self, verbose: bool = True) -> dict:
        """
        Testa diferentes tamanhos de dicionário e encontra o ótimo.
        Retorna dict com resultados e recomendação.
        """
        if verbose:
            print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
            print(f"{Fore.WHITE}📏 ANÁLISE DE TAMANHO ÓTIMO DE DICIONÁRIO{Style.RESET_ALL}")
            print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
            print(f"\n   📊 Amostras: {len(self.samples)}")
            print(f"   📦 Conteúdo total: {self.total_content_bytes / (1024*1024):.1f} MB")

        # Baseline: compressão sem dicionário
        cctx_plain = zstd.ZstdCompressor(level=9)
        plain_sizes = [len(cctx_plain.compress(s)) for s in self.samples]
        total_plain = sum(plain_sizes)
        ratio_plain = total_plain / self.total_content_bytes * 100

        if verbose:
            print(f"\n   🗜️  Baseline (sem dict): {total_plain / (1024*1024):.1f} MB ({ratio_plain:.1f}%)")

        results = []
        best_size_kb = 0
        best_net_gain = 0

        for size_kb in self.CANDIDATE_SIZES_KB:
            dict_size = size_kb * 1024

            # Treina dicionário
            try:
                dict_data = zstd.train_dictionary(dict_size, self.samples)
                dict_bytes = dict_data.as_bytes()
                actual_dict_size = len(dict_bytes)
            except Exception as e:
                if verbose:
                    print(f"   ⚠️  {size_kb} KB: falha no treinamento ({e})")
                continue

            # Comprime com dicionário
            cctx_dict = zstd.ZstdCompressor(
                level=9,
                dict_data=zstd.ZstdCompressionDict(dict_bytes)
            )
            dict_sizes = [len(cctx_dict.compress(s)) for s in self.samples]
            total_dict = sum(dict_sizes)
            ratio_dict = total_dict / self.total_content_bytes * 100

            # Calcula ganho líquido
            savings_bytes = total_plain - total_dict
            net_gain = savings_bytes - actual_dict_size
            roi = (net_gain / actual_dict_size * 100) if actual_dict_size > 0 else 0

            results.append({
                'size_kb': size_kb,
                'actual_dict_bytes': actual_dict_size,
                'total_compressed': total_dict,
                'ratio': ratio_dict,
                'savings_vs_plain': savings_bytes,
                'net_gain': net_gain,
                'roi_pct': roi,
                'pays_for_itself': net_gain > 0,
            })

            if verbose:
                pays = "✅" if net_gain > 0 else "❌"
                print(f"   📦 {size_kb:>5} KB | ratio {ratio_dict:>5.1f}% | "
                      f"ganho {savings_bytes/(1024*1024):>6.1f} MB | "
                      f"líquido {net_gain/(1024*1024):>6.1f} MB | "
                      f"ROI {roi:>6.0f}% {pays}")

            if net_gain > best_net_gain:
                best_net_gain = net_gain
                best_size_kb = size_kb

        # Projeção para o corpus completo
        # (as amostras são uma fração; projetamos linearmente)
        projection_factor = 1.0  # Se as amostras já são representativas

        if verbose:
            print(f"\n{'─' * 70}")
            print(f"   🏆 TAMANHO RECOMENDADO: {Fore.GREEN}{best_size_kb} KB{Style.RESET_ALL}")
            if best_net_gain > 0:
                print(f"   💰 Ganho líquido projetado: {best_net_gain/(1024*1024):.1f} MB")
            else:
                print(f"   ⚠️  Nenhum tamanho se paga — usar Zstd puro")
            print(f"{'═' * 70}\n")

        return {
            'baseline_ratio': ratio_plain,
            'baseline_bytes': total_plain,
            'results': results,
            'recommended_size_kb': best_size_kb,
            'recommended_net_gain': best_net_gain,
            'total_content_bytes': self.total_content_bytes,
        }

    def train_optimal(self, output_path: str = None) -> Tuple[bytes, int]:
        """Treina o dicionário no tamanho ótimo e retorna (dict_bytes, size_kb)."""
        analysis = self.analyze(verbose=False)
        best_kb = analysis['recommended_size_kb']

        if best_kb == 0:
            return None, 0

        dict_size = best_kb * 1024
        dict_data = zstd.train_dictionary(dict_size, self.samples)
        dict_bytes = dict_data.as_bytes()

        if output_path:
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            Path(output_path).write_bytes(dict_bytes)
            print(f"{Fore.GREEN}✅ Dicionário ótimo ({best_kb} KB) salvo: {output_path}{Style.RESET_ALL}")

        return dict_bytes, best_kb