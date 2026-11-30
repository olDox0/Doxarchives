# autopilot.py
# -*- coding: utf-8 -*-
"""
Autopilot — Sistema de auto-cura e preparação automática do ambiente.
=======================================================================
Roda silenciosamente antes de qualquer comando CLI e garante:
1. Dicionário Zstd existe (treina se necessário)
2. Banco de dados está íntegro
3. Imports estão corretos
4. Patches automáticos aplicados
"""
import sys
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

class Autopilot:
    """Sistema de auto-cura para o Thotharchive."""
    
    def __init__(self, verbose=False):
        self.verbose = verbose
        self.data_dir = PROJECT_ROOT / "data"
        self.default_db = self.data_dir / "thoth_zstd_v8.db"
        self.default_dict = self.data_dir / "thoth_dictionary.zdict"
        self.fixes_applied = []
    
    def run(self):
        """Executa todas as verificações e correções automáticas."""
        if self.verbose:
            print("🤖 [AUTOPILOT] Iniciando verificação automática...")
        
        # 1. Verificar e criar dicionário se necessário
        self._ensure_dictionary()
        
        # 2. Verificar imports críticos
        self._fix_imports()
        
        # 3. Aplicar patches automáticos
        self._apply_patches()
        
        if self.verbose and self.fixes_applied:
            print(f"✅ [AUTOPILOT] {len(self.fixes_applied)} correção(ões) aplicada(s)")
        elif self.verbose:
            print("✅ [AUTOPILOT] Ambiente OK")
    
    def _ensure_dictionary(self):
        """Garante que o dicionário Zstd existe."""
        if self.default_dict.exists():
            if self.verbose:
                print("  ✓ Dicionário Zstd presente")
            return
        
        if not self.default_db.exists():
            if self.verbose:
                print("  ⚠ Banco de dados não encontrado, pulando treinamento")
            return
        
        if self.verbose:
            print("  🧠 Dicionário ausente, treinando automaticamente...")
        
        try:
            from src.houses.thoth_engine.dictionary_trainer import DictionaryTrainer
            
            trainer = DictionaryTrainer(str(self.default_db))
            samples = trainer.extract_training_data(sample_size=5000)
            
            if samples:
                dict_bytes = trainer.train_dictionary(samples, dict_size=110 * 1024)
                trainer.save_dictionary(dict_bytes, str(self.default_dict))
                self.fixes_applied.append("Dicionário Zstd treinado")
                if self.verbose:
                    print(f"  ✅ Dicionário criado: {self.default_dict.name}")
            else:
                if self.verbose:
                    print("  ⚠ Sem samples suficientes para treinar")
                    
        except Exception as e:
            if self.verbose:
                print(f"  ❌ Falha ao treinar dicionário: {e}")
    
    def _fix_imports(self):
        """Corrige imports quebrados no strap_pipeline.py."""
        pipeline_file = PROJECT_ROOT / "src" / "houses" / "thoth_engine" / "strap_pipeline.py"
        
        if not pipeline_file.exists():
            return
        
        content = pipeline_file.read_text(encoding='utf-8')
        
        # Verifica se o import antigo ainda existe
        if "from .indexer import HadesIndexer" in content:
            if self.verbose:
                print("  🔧 Corrigindo import no strap_pipeline.py...")
            
            # Substitui pelo import correto
            new_content = content.replace(
                "from .indexer import HadesIndexer",
                "from .hades_indexer_v8 import HadesIndexerV8 as HadesIndexer"
            )
            
            # Corrige a chamada do add_article (remove o 4º argumento)
            new_content = new_content.replace(
                """indexer.add_article(
                    article.get('path', 'unknown'),
                    article.get('title', 'Untitled'),
                    article['clean_text'],
                    article.get('size', len(article['clean_text']))
                )""",
                """indexer.add_article(
                    article.get('path', 'unknown'),
                    article.get('title', 'Untitled'),
                    article['clean_text']
                )"""
            )
            
            pipeline_file.write_text(new_content, encoding='utf-8')
            self.fixes_applied.append("Import corrigido no strap_pipeline.py")
            if self.verbose:
                print("  ✅ strap_pipeline.py corrigido")
    
    def _apply_patches(self):
        """Aplica patches automáticos no código."""
        # Patch 1: Ganesha (corrige real_title)
        ganesha_file = PROJECT_ROOT / "src" / "houses" / "benzaiten_gui" / "ganesha_index.py"
        
        if ganesha_file.exists():
            content = ganesha_file.read_text(encoding='utf-8')
            
            if "real_title" in content:
                if self.verbose:
                    print("  🔧 Aplicando patch no ganesha_index.py...")
                
                # Substitui a query problemática
                old_query = '''"SELECT COALESCE(NULLIF(real_title,''), title) t FROM articles "
                "WHERE COALESCE(NULLIF(real_title,''), title) IS NOT NULL "
                "  AND length(COALESCE(NULLIF(real_title,''), title)) BETWEEN 2 AND 90"'''
                
                new_query = '''"SELECT title t FROM articles "
                "WHERE title IS NOT NULL "
                "  AND length(title) BETWEEN 2 AND 90"'''
                
                new_content = content.replace(old_query, new_query)
                
                if new_content != content:
                    ganesha_file.write_text(new_content, encoding='utf-8')
                    self.fixes_applied.append("Ganesha corrigido (real_title removido)")
                    if self.verbose:
                        print("  ✅ ganesha_index.py corrigido")

# Instância global para uso rápido
_autopilot = Autopilot(verbose=os.environ.get('AUTOPILOT_VERBOSE') == '1')

def run_autopilot():
    """Função pública para rodar o autopilot."""
    _autopilot.run()

if __name__ == "__main__":
    _autopilot.verbose = True
    _autopilot.run()