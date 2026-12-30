# src/houses/thoth_engine/diagnostics.py
# -*- coding: utf-8 -*-
"""
Thoth Diagnostics — Módulo de Apoio para Investigação do Pipeline.
Compliance: PASC 8.15 (Fail-Control), PASC 6.4 (Well-Processing).
"""
import os
import sys
import sqlite3
import zstandard as zstd
import json
from pathlib import Path

# 🔥 CORREÇÃO: Adiciona o caminho do projeto ao sys.path para execução direta
project_root = Path(__file__).resolve().parent.parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from utils.doxcolors import Fore, Style

class ThothDiagnostics:
    """Ferramenta de diagnóstico para o pipeline Thoth."""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.dctx = zstd.ZstdDecompressor()
        self.cctx = zstd.ZstdCompressor(level=3)
    
    def diagnose_schema(self):
        """Diagnostica o esquema do banco de dados."""
        print(f"\n{Fore.CYAN}🔍 [DIAGNOSTIC] Esquema do Banco de Dados{Style.RESET_ALL}")
        print("=" * 60)
        
        # Lista todas as tabelas
        tables = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        
        print(f"\n📋 Tabelas encontradas: {len(tables)}")
        for table in tables:
            table_name = table['name']
            count = self.conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
            print(f"   • {table_name}: {count} registros")
        
        # Verifica o esquema da tabela articles
        print(f"\n📋 Esquema da tabela 'articles':")
        schema = self.conn.execute("PRAGMA table_info(articles)").fetchall()
        for col in schema:
            print(f"   • {col['name']}: {col['type']}")
        
        # Verifica o esquema do FTS5
        print(f"\n📋 Esquema do FTS5 'articles_fts':")
        try:
            fts_schema = self.conn.execute("PRAGMA table_info(articles_fts)").fetchall()
            for col in fts_schema:
                print(f"   • {col['name']}: {col['type']}")
        except Exception as e:
            print(f"   ❌ Erro ao ler FTS5: {e}")
        
        # Verifica se o FTS5 tem a configuração correta
        print(f"\n📋 Configuração do FTS5:")
        try:
            fts_config = self.conn.execute(
                "SELECT sql FROM sqlite_master WHERE name='articles_fts'"
            ).fetchone()
            if fts_config:
                print(f"   SQL: {fts_config['sql']}")
        except Exception as e:
            print(f"   ❌ Erro ao ler configuração: {e}")
    
    def diagnose_compression(self):
        """Diagnostica a compressão dos dados."""
        print(f"\n{Fore.CYAN}🔍 [DIAGNOSTIC] Compressão de Dados{Style.RESET_ALL}")
        print("=" * 60)
        
        # Amostra de 10 artigos
        sample = self.conn.execute(
            "SELECT id, title, compressed_content, raw_size FROM articles LIMIT 10"
        ).fetchall()
        
        print(f"\n📊 Amostra de {len(sample)} artigos:")
        print(f"{'ID':<6} {'Title':<30} {'Raw Size':<12} {'Comp Size':<12} {'Ratio':<8}")
        print("-" * 70)
        
        total_raw = 0
        total_comp = 0
        
        for row in sample:
            raw_size = row['raw_size']
            comp_size = len(row['compressed_content'])
            ratio = (comp_size / raw_size * 100) if raw_size > 0 else 0
            
            total_raw += raw_size
            total_comp += comp_size
            
            print(f"{row['id']:<6} {row['title'][:28]:<30} {raw_size:<12} {comp_size:<12} {ratio:.1f}%")
        
        print("-" * 70)
        avg_ratio = (total_comp / total_raw * 100) if total_raw > 0 else 0
        print(f"{'TOTAL':<6} {'':<30} {total_raw:<12} {total_comp:<12} {avg_ratio:.1f}%")
        
        # Verifica se a descompressão funciona
        print(f"\n🔍 Teste de Descompressão:")
        try:
            first_row = sample[0]
            decompressed = self.dctx.decompress(first_row['compressed_content'])
            print(f"   ✅ Descompressão bem-sucedida")
            print(f"   • Tamanho original: {first_row['raw_size']} bytes")
            print(f"   • Tamanho descomprimido: {len(decompressed)} bytes")
            print(f"   • Conteúdo (primeiros 100 chars): {decompressed[:100].decode('utf-8', errors='ignore')}...")
        except Exception as e:
            print(f"   ❌ Erro na descompressão: {e}")
    
    def diagnose_fts5(self):
        """Diagnostica o índice FTS5."""
        print(f"\n{Fore.CYAN}🔍 [DIAGNOSTIC] Índice FTS5{Style.RESET_ALL}")
        print("=" * 60)
        
        # Verifica se o FTS5 tem dados
        fts_count = self.conn.execute("SELECT COUNT(*) FROM articles_fts").fetchone()[0]
        print(f"\n📊 Registros no FTS5: {fts_count}")
        
        # 🔥 CORREÇÃO: Remove a dependência do dbstat (não disponível em todas as builds do SQLite)
        # Usa PRAGMA page_count e page_size para estimar o tamanho
        try:
            page_count = self.conn.execute("PRAGMA page_count").fetchone()[0]
            page_size = self.conn.execute("PRAGMA page_size").fetchone()[0]
            total_size = (page_count * page_size) / (1024 * 1024)
            print(f"📊 Tamanho total do banco: {total_size:.2f} MB")
        except Exception as e:
            print(f"   ⚠️  Não foi possível calcular o tamanho: {e}")
        
        # Testa uma busca simples
        print(f"\n🔍 Teste de Busca FTS5:")
        test_queries = ["oxidation", "acid", "python", "database"]
        
        for query in test_queries:
            try:
                results = self.conn.execute(
                    "SELECT rowid, title FROM articles_fts WHERE articles_fts MATCH ? LIMIT 3",
                    (query,)
                ).fetchall()
                print(f"   • '{query}': {len(results)} resultados")
                for r in results:
                    print(f"      - {r['title']}")
            except Exception as e:
                print(f"   ❌ Erro na busca '{query}': {e}")
    
    def diagnose_db_size(self):
        """Diagnostica o tamanho do banco de dados."""
        print(f"\n{Fore.CYAN}🔍 [DIAGNOSTIC] Tamanho do Banco de Dados{Style.RESET_ALL}")
        print("=" * 60)
        
        # Tamanho total do arquivo
        file_size = os.path.getsize(self.db_path)
        print(f"\n📊 Tamanho total do arquivo: {file_size / 1024 / 1024:.2f} MB")
        
        # 🔥 CORREÇÃO: Remove a dependência do dbstat
        # Usa PRAGMA para obter informações de fragmentação
        try:
            page_count = self.conn.execute("PRAGMA page_count").fetchone()[0]
            freelist_count = self.conn.execute("PRAGMA freelist_count").fetchone()[0]
            bloat_pct = (freelist_count / page_count * 100) if page_count > 0 else 0
            print(f"   • Páginas totais: {page_count}")
            print(f"   • Páginas livres: {freelist_count}")
            print(f"   • Fragmentação: {bloat_pct:.2f}%")
        except Exception as e:
            print(f"   ⚠️  Não foi possível calcular fragmentação: {e}")
    
    def run_full_diagnostic(self):
        """Executa o diagnóstico completo."""
        print(f"\n{Fore.PRIMARY}🔬 [THOTH DIAGNOSTICS] Iniciando Diagnóstico Completo...{Style.RESET_ALL}")
        print(f"📂 Banco: {self.db_path}")
        
        self.diagnose_schema()
        self.diagnose_compression()
        self.diagnose_fts5()
        self.diagnose_db_size()
        
        print(f"\n{Fore.SUCCESS}✅ Diagnóstico Concluído!{Style.RESET_ALL}")
    
    def close(self):
        """Fecha a conexão com o banco."""
        if self.conn:
            self.conn.close()


def main():
    """Função principal para execução standalone."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Thoth Diagnostics")
    parser.add_argument("db_path", help="Caminho para o banco de dados")
    parser.add_argument("--schema", action="store_true", help="Diagnostica apenas o esquema")
    parser.add_argument("--compression", action="store_true", help="Diagnostica apenas a compressão")
    parser.add_argument("--fts5", action="store_true", help="Diagnostica apenas o FTS5")
    parser.add_argument("--size", action="store_true", help="Diagnostica apenas o tamanho")
    
    args = parser.parse_args()
    
    if not os.path.exists(args.db_path):
        print(f"❌ Erro: Banco de dados não encontrado: {args.db_path}")
        sys.exit(1)
    
    diag = ThothDiagnostics(args.db_path)
    
    try:
        if args.schema:
            diag.diagnose_schema()
        elif args.compression:
            diag.diagnose_compression()
        elif args.fts5:
            diag.diagnose_fts5()
        elif args.size:
            diag.diagnose_db_size()
        else:
            diag.run_full_diagnostic()
    finally:
        diag.close()


if __name__ == "__main__":
    main()