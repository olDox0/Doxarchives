# src/houses/thoth_engine/dict_trainer_per_zim.py
# -*- coding: utf-8 -*-
"""
Dict Trainer Per-ZIM — Treina dicionário Zstd específico para cada ZIM.
"""
import zstandard as zstd
from pathlib import Path
from typing import List
from utils.doxcolors import Fore, Style


class DictTrainerPerZIM:
    """Treina dicionário Zstd otimizado para um ZIM específico."""

    def __init__(self, zim_path: str, dict_size_kb: int = 110):
        self.zim_path = Path(zim_path)
        self.dict_size = dict_size_kb * 1024
        self.zim_name = self.zim_path.stem

    def extract_samples(self, samples: int = 5000) -> List[bytes]:
        """Extrai amostras de texto do ZIM."""
        from .extractor import ZIMExtractor

        extractor = ZIMExtractor(str(self.zim_path))
        samples_list = []

        for article in extractor.yield_articles():
            text = article.get('clean_text', '')
            if len(text) > 100:
                samples_list.append(text.encode('utf-8'))
            if len(samples_list) >= samples:
                break

        return samples_list

    def train(self, samples: List[bytes]) -> bytes:
        """Treina o dicionário Zstd."""
        print(f"{Fore.CYAN}🧠 Treinando dicionário para {self.zim_name}...{Style.RESET_ALL}")
        print(f"   📊 Amostras: {len(samples)}")
        print(f"   📏 Tamanho alvo: {self.dict_size // 1024} KB")

        dict_data = zstd.train_dictionary(self.dict_size, samples)
        dict_bytes = dict_data.as_bytes()

        print(f"{Fore.GREEN}✅ Dicionário treinado!{Style.RESET_ALL}")
        print(f"   📦 Tamanho real: {len(dict_bytes) / 1024:.1f} KB")

        return dict_bytes

    def save(self, dict_bytes: bytes, output_dir: str = "data/dicts"):
        """Salva o dicionário."""
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        dict_file = output_path / f"{self.zim_name}.zdict"
        dict_file.write_bytes(dict_bytes)

        print(f"{Fore.GREEN}✅ Dicionário salvo em: {dict_file}{Style.RESET_ALL}")
        return dict_file

    def test_effectiveness(self, dict_bytes: bytes, samples: List[bytes]) -> dict:
        """Testa a eficácia do dicionário."""
        cctx_plain = zstd.ZstdCompressor(level=9)
        cctx_dict = zstd.ZstdCompressor(level=9, dict_data=zstd.ZstdCompressionDict(dict_bytes))

        plain_sizes = []
        dict_sizes = []
        original_sizes = []

        for sample in samples[:100]:
            original_sizes.append(len(sample))
            plain_sizes.append(len(cctx_plain.compress(sample)))
            dict_sizes.append(len(cctx_dict.compress(sample)))

        avg_original = sum(original_sizes) / len(original_sizes)
        avg_plain = sum(plain_sizes) / len(plain_sizes)
        avg_dict = sum(dict_sizes) / len(dict_sizes)

        ratio_plain = avg_plain / avg_original * 100
        ratio_dict = avg_dict / avg_original * 100
        improvement = (avg_plain - avg_dict) / avg_plain * 100

        print(f"\n{Fore.YELLOW}📊 EFICÁCIA DO DICIONÁRIO:{Style.RESET_ALL}")
        print(f"   📦 Original médio   : {avg_original:.0f} bytes")
        print(f"   🗜️  Zstd sem dict   : {avg_plain:.0f} bytes ({ratio_plain:.1f}%)")
        print(f"   🗜️  Zstd com dict   : {avg_dict:.0f} bytes ({ratio_dict:.1f}%)")
        print(f"   🚀 Melhoria         : {Fore.GREEN}{improvement:.1f}%{Style.RESET_ALL}")

        return {
            'ratio_plain': ratio_plain,
            'ratio_dict': ratio_dict,
            'improvement': improvement
        }