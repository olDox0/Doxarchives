# src/houses/thoth_engine/zstd_vector_compressor.py
# -*- coding: utf-8 -*-
"""
Zstd Vector Compressor — Compressão Zstd com Dicionário Vetorizado.
Arquitetura previsível para a CPU (sem branches complexos).
"""
import zstandard as zstd
from pathlib import Path
from typing import Optional, Tuple
from utils.doxcolors import Fore, Style


class ZstdVectorCompressor:
    """
    Compressor Zstd com dicionário vetorizado.
    
    Estratégia:
    1. Carrega dicionário Zstd uma única vez (no __init__)
    2. Cria compressor e decompressor COM dicionário
    3. Lookup O(1) — sem branches, previsível para CPU
    
    Vantagens:
    • Zero overhead de carregamento por artigo
    • Previsível para branch predictor da CPU
    • Cache-friendly (dicionário em memória contígua)
    """
    
    def __init__(self, dict_path: str, level: int = 9):
        self.dict_path = Path(dict_path)
        self.level = level
        self._dict_data: Optional[zstd.ZstdCompressionDict] = None
        self._compressor: Optional[zstd.ZstdCompressor] = None
        self._decompressor: Optional[zstd.ZstdDecompressor] = None
        
        self._load_dictionary()
    
    def _load_dictionary(self):
        """Carrega o dicionário Zstd uma única vez."""
        if not self.dict_path.exists():
            raise FileNotFoundError(f"Dicionário não encontrado: {self.dict_path}")
        
        with open(self.dict_path, 'rb') as f:
            dict_bytes = f.read()
        
        self._dict_data = zstd.ZstdCompressionDict(dict_bytes)
        self._compressor = zstd.ZstdCompressor(level=self.level, dict_data=self._dict_data)
        self._decompressor = zstd.ZstdDecompressor(dict_data=self._dict_data)
        
        print(f"{Fore.GREEN}✅ Dicionário Zstd carregado: {self.dict_path.name} ({len(dict_bytes) / 1024:.1f} KB){Style.RESET_ALL}")
    
    def compress(self, data: bytes) -> bytes:
        """Comprime dados usando o dicionário vetorizado."""
        return self._compressor.compress(data)
    
    def decompress(self, compressed: bytes) -> bytes:
        """Descomprime dados usando o dicionário vetorizado."""
        return self._decompressor.decompress(compressed)
    
    def compress_text(self, text: str) -> Tuple[bytes, int]:
        """
        Comprime texto UTF-8.
        Retorna (compressed_bytes, original_size).
        """
        data = text.encode('utf-8')
        compressed = self.compress(data)
        return compressed, len(data)
    
    def decompress_text(self, compressed: bytes) -> str:
        """Descomprime e decodifica UTF-8."""
        data = self.decompress(compressed)
        return data.decode('utf-8')
    
    def get_stats(self) -> dict:
        """Retorna estatísticas do compressor."""
        return {
            'dict_path': str(self.dict_path),
            'dict_size_kb': self._dict_data.dict_size() / 1024 if self._dict_data else 0,
            'compression_level': self.level,
            'dict_loaded': self._dict_data is not None
        }