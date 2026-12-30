# src/houses/thoth_engine/dictionary_trainer.py
# -*- coding: utf-8 -*-
"""
DictionaryTrainer — Treina dicionário Zstd customizado para HTML do Wikipedia.
Compliance: PASC 6.4, ADR-002 (Zstd Dictionary Training).
"""
import sqlite3
import zstandard as zstd
import os
from pathlib import Path
from utils.doxcolors import Fore, Style

class DictionaryTrainer:
    """Treina dicionário Zstd otimizado para o domínio específico."""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.dctx = zstd.ZstdDecompressor()
        
    def extract_training_data(self, sample_size: int = 5000) -> list:
        """Extrai dados de treinamento do banco como samples individuais."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute(
            "SELECT compressed_content FROM articles LIMIT ?",
            (sample_size,)
        )
        
        training_samples = []
        for row in cursor:
            try:
                html = self.dctx.decompress(row[0]).decode('utf-8', errors='ignore')
                # 🔥 CORREÇÃO: Retorna samples individuais, não concatenados
                training_samples.append(html.encode('utf-8'))
            except Exception:
                continue
        
        conn.close()
        
        total_size = sum(len(s) for s in training_samples)
        print(f"{Fore.GREEN}✅ Extraídos {len(training_samples)} samples ({total_size / 1024 / 1024:.1f} MB){Style.RESET_ALL}")
        print(f"   📏 Tamanho médio por sample: {total_size / len(training_samples) / 1024:.1f} KB")
        
        return training_samples
    
    def train_dictionary(self, training_samples: list, dict_size: int = 110 * 1024) -> bytes:
        """Treina o dicionário Zstd com múltiplos samples."""
        print(f"{Fore.CYAN}🧠 Treinando dicionário Zstd ({dict_size // 1024} KB) com {len(training_samples)} samples...{Style.RESET_ALL}")
        
        # Treina o dicionário
        dict_data = zstd.train_dictionary(dict_size, training_samples)
        
        # 🔥 CORREÇÃO: Usa as_bytes() em vez de dict_content()
        dict_bytes = dict_data.as_bytes()
        
        print(f"{Fore.GREEN}✅ Dicionário treinado!{Style.RESET_ALL}")
        print(f"   📦 Tamanho: {len(dict_bytes) / 1024:.1f} KB")
        
        return dict_bytes
    
    def save_dictionary(self, dict_content: bytes, output_path: str):
        """Salva o dicionário em arquivo."""
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'wb') as f:
            f.write(dict_content)
        
        print(f"{Fore.GREEN}✅ Dicionário salvo em: {output_path}{Style.RESET_ALL}")
    
    def test_dictionary_effectiveness(self, dict_content: bytes, sample_size: int = 100) -> dict:
        """Testa a eficácia do dicionário treinado."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute(
            "SELECT compressed_content FROM articles LIMIT ?",
            (sample_size,)
        )
        
        # Compressores
        cctx_default = zstd.ZstdCompressor(level=9)
        # 🔥 CORREÇÃO: Cria o ZstdCompressionDict a partir dos bytes
        dict_obj = zstd.ZstdCompressionDict(dict_content)
        cctx_dict = zstd.ZstdCompressor(level=9, dict_data=dict_obj)
        
        default_sizes = []
        dict_sizes = []
        original_sizes = []
        
        for row in cursor:
            try:
                html = self.dctx.decompress(row[0]).decode('utf-8', errors='ignore')
                html_bytes = html.encode('utf-8')
                
                original_sizes.append(len(html_bytes))
                default_sizes.append(len(cctx_default.compress(html_bytes)))
                dict_sizes.append(len(cctx_dict.compress(html_bytes)))
            except Exception:
                continue
        
        conn.close()
        
        avg_original = sum(original_sizes) / len(original_sizes)
        avg_default = sum(default_sizes) / len(default_sizes)
        avg_dict = sum(dict_sizes) / len(dict_sizes)
        
        ratio_default = (avg_default / avg_original * 100) if avg_original > 0 else 0
        ratio_dict = (avg_dict / avg_original * 100) if avg_original > 0 else 0
        
        improvement = ((avg_default - avg_dict) / avg_default * 100) if avg_default > 0 else 0
        
        print(f"\n{Fore.CYAN}📊 Comparação de Compressão:{Style.RESET_ALL}")
        print(f"   📦 Original médio: {avg_original:.0f} bytes")
        print(f"   🗜️  Sem dicionário: {avg_default:.0f} bytes ({ratio_default:.1f}%)")
        print(f"   🗜️  Com dicionário: {avg_dict:.0f} bytes ({ratio_dict:.1f}%)")
        print(f"   🚀 Melhoria: {improvement:.1f}%")
        
        return {
            'ratio_default': ratio_default,
            'ratio_dict': ratio_dict,
            'improvement': improvement
        }

def main():
    import click
    
    @click.command()
    @click.option('--db', default='data/thoth.db', help='Banco de dados.')
    @click.option('--output', default='data/thoth_dictionary.zdict', help='Arquivo de saída.')
    @click.option('--samples', default=5000, help='Número de amostras.')
    @click.option('--dict-size', default=110, help='Tamanho do dicionário em KB.')
    def train(db, output, samples, dict_size):
        """🧠 [TRAIN] Treina dicionário Zstd customizado para HTML."""
        trainer = DictionaryTrainer(db)
        
        print(f"{Fore.CYAN}🧠 [TRAIN] Iniciando treinamento de dicionário...{Style.RESET_ALL}")
        print(f"   📦 Banco: {db}")
        print(f"   📊 Amostras: {samples}")
        print(f"   📏 Tamanho do dicionário: {dict_size} KB")
        
        # Extrai dados de treinamento
        training_samples = trainer.extract_training_data(samples)
        
        # Treina o dicionário
        dict_content = trainer.train_dictionary(training_samples, dict_size * 1024)
        
        # Salva o dicionário
        trainer.save_dictionary(dict_content, output)
        
        # Testa eficácia
        results = trainer.test_dictionary_effectiveness(dict_content)
        
        print(f"\n{Fore.GREEN}✅ Treinamento concluído!{Style.RESET_ALL}")
        print(f"   💡 Use o dicionário para reindexar o banco:")
        print(f"   💡 thotharch reindex --db {db} --dict {output}")
    
    train()

if __name__ == "__main__":
    main()