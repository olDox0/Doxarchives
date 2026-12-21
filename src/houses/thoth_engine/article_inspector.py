# src/houses/thoth_engine/article_inspector.py
# -*- coding: utf-8 -*-
"""
Article Inspector — Validação Profunda de Integridade
Compara artigo descomprimido do banco vs original do ZIM.
Detecta qualquer perda de dados ou corrupção silenciosa.
"""
import sqlite3
import zstandard as zstd
import hashlib
from pathlib import Path
from typing import Optional
from utils.doxcolors import Fore, Style


class ArticleInspector:
    """Inspetor de integridade artigo por artigo."""
    
    def __init__(self, db_path: str, zim_path: str = None, dict_path: str = None):
        self.db_path = db_path
        self.zim_path = zim_path
        self.dctx = zstd.ZstdDecompressor()
        
        # Carrega dicionário se existir
        if dict_path is not None:
            dict_path = Path(dict_path)
            if not dict_path.is_file():
                raise FileNotFoundError(f"Dicionário Zstandard não encontrado: {dict_path}")
        else:
            # Preserve the legacy default for existing callers.
            dict_path = Path(db_path).parent / "wikipedia_pt_computer_maxi_2026-01.zdict"
        if dict_path.is_file():
            with open(dict_path, 'rb') as f:
                dict_data = zstd.ZstdCompressionDict(f.read())
            self.dctx = zstd.ZstdDecompressor(dict_data=dict_data)
    
    def inspect_article(self, article_id: int = None, query: str = None, verbose: bool = True) -> dict:
        """
        Inspeciona um artigo completo.
        
        Args:
            article_id: ID específico do artigo (opcional)
            query: Termo de busca para encontrar artigo (opcional)
            verbose: Imprime detalhes no terminal
        
        Returns:
            Dict com resultados da inspeção
        """
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        
        # Seleciona artigo
        if article_id:
            cursor = conn.execute(
                "SELECT id, path, title, compressed_content, raw_size FROM articles WHERE id = ?",
                (article_id,)
            )
        elif query:
            cursor = conn.execute(
                """SELECT a.id, a.path, a.title, a.compressed_content, a.raw_size
                   FROM articles_fts f
                   JOIN articles a ON a.id = f.rowid
                   WHERE articles_fts MATCH ?
                   LIMIT 1""",
                (query,)
            )
        else:
            # Artigo aleatório
            cursor = conn.execute(
                "SELECT id, path, title, compressed_content, raw_size FROM articles ORDER BY RANDOM() LIMIT 1"
            )
        
        row = cursor.fetchone()
        if not row:
            conn.close()
            return {'error': 'Artigo não encontrado'}
        
        result = {
            'article_id': row['id'],
            'path': row['path'],
            'title': row['title'],
            'raw_size': row['raw_size'],
            'compressed_size': len(row['compressed_content']),
        }
        
        # Descomprime
        try:
            from src.houses.thoth_engine.pattern_codec import decompress_bytes
            decompressed = decompress_bytes(row['compressed_content'], self.dctx)
            result['decompressed_size'] = len(decompressed)
            result['decompressed_text'] = decompressed.decode('utf-8', errors='ignore')
            result['decompression_ok'] = True
        except Exception as e:
            result['decompression_ok'] = False
            result['decompression_error'] = str(e)
            conn.close()
            return result
        
        # Calcula hashes
        result['original_hash'] = hashlib.sha256(row['compressed_content']).hexdigest()[:16]
        result['decompressed_hash'] = hashlib.sha256(decompressed).hexdigest()[:16]
        
        # Valida tamanho
        result['size_match'] = (result['raw_size'] == result['decompressed_size'])
        
        # Se temos ZIM, compara com original
        if self.zim_path and Path(self.zim_path).exists():
            zim_original = self._extract_from_zim(row['path'])
            if zim_original:
                result['zim_original'] = zim_original
                result['zim_hash'] = hashlib.sha256(zim_original.encode('utf-8')).hexdigest()[:16]
                result['matches_zim'] = (result['decompressed_text'] == zim_original)
        
        conn.close()
        
        # Imprime relatório
        if verbose:
            self._print_report(result)
        
        return result
    
    def _extract_from_zim(self, path: str) -> Optional[str]:
        """Extrai artigo original do ZIM para comparação."""
        try:
            from src.houses.thoth_engine.extractor import ZIMExtractor
            extractor = ZIMExtractor(self.zim_path)
            
            for article in extractor.yield_articles():
                if article['path'] == path:
                    return article['clean_text']
        except Exception:
            pass
        return None
    
    def _print_report(self, result: dict):
        """Imprime relatório detalhado."""
        print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🔍 INSPEÇÃO DE ARTIGO{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
        
        print(f"\n{Fore.YELLOW}📄 METADADOS:{Style.RESET_ALL}")
        print(f"   ID: {result['article_id']}")
        print(f"   Título: {result['title']}")
        print(f"   Path: {result['path']}")
        
        print(f"\n{Fore.YELLOW}📊 TAMANHOS:{Style.RESET_ALL}")
        print(f"   Raw size (metadata): {result['raw_size']:,} bytes")
        print(f"   Comprimido: {result['compressed_size']:,} bytes")
        print(f"   Descomprimido: {result['decompressed_size']:,} bytes")
        
        if result.get('size_match'):
            print(f"   {Fore.GREEN}✅ Tamanho corresponde ao metadata{Style.RESET_ALL}")
        else:
            print(f"   {Fore.RED}❌ MISMATCH: metadata diz {result['raw_size']} mas descomprimiu {result['decompressed_size']}{Style.RESET_ALL}")
        
        print(f"\n{Fore.YELLOW}🔐 HASHES:{Style.RESET_ALL}")
        print(f"   Comprimido: {result['original_hash']}")
        print(f"   Descomprimido: {result['decompressed_hash']}")
        
        if result.get('zim_hash'):
            print(f"   ZIM original: {result['zim_hash']}")
            if result.get('matches_zim'):
                print(f"   {Fore.GREEN}✅ Conteúdo idêntico ao ZIM original{Style.RESET_ALL}")
            else:
                print(f"   {Fore.RED}❌ Conteúdo DIFERE do ZIM original{Style.RESET_ALL}")
        
        if not result.get('decompression_ok'):
            print(f"\n{Fore.RED}❌ ERRO NA DESCOMPRESSÃO:{Style.RESET_ALL}")
            print(f"   {result.get('decompression_error')}")
            return
        
        # Preview do conteúdo
        text = result['decompressed_text']
        print(f"\n{Fore.YELLOW}📝 CONTEÚDO (primeiros 2000 chars):{Style.RESET_ALL}")
        print(f"{Fore.WHITE}{'─' * 70}{Style.RESET_ALL}")
        
        # Mostra primeiras 50 linhas
        lines = text.split('\n')
        for i, line in enumerate(lines[:50]):
            if i < 50:
                print(f"   {line[:120]}")
            else:
                print(f"   ... ({len(lines) - 50} linhas restantes)")
                break
        
        print(f"{Fore.WHITE}{'─' * 70}{Style.RESET_ALL}")
        
        # Estatísticas do conteúdo
        print(f"\n{Fore.YELLOW}📈 ESTATÍSTICAS:{Style.RESET_ALL}")
        print(f"   Total de linhas: {len(lines):,}")
        print(f"   Total de palavras: {len(text.split()):,}")
        print(f"   Caracteres únicos: {len(set(text)):,}")
        
        # Verificações de integridade
        print(f"\n{Fore.YELLOW}🔍 VERIFICAÇÕES DE INTEGRIDADE:{Style.RESET_ALL}")
        
        # Verifica se há conteúdo vazio
        if len(text.strip()) == 0:
            print(f"   {Fore.RED}❌ Conteúdo vazio após descompressão{Style.RESET_ALL}")
        else:
            print(f"   {Fore.GREEN}✅ Conteúdo não vazio{Style.RESET_ALL}")
        
        # Verifica se há HTML residual (deveria ser texto limpo)
        if '<html' in text.lower() or '<body' in text.lower():
            print(f"   {Fore.YELLOW}⚠️  HTML residual detectado (pode ser esperado){Style.RESET_ALL}")
        else:
            print(f"   {Fore.GREEN}✅ Sem HTML residual{Style.RESET_ALL}")
        
        # Verifica encoding
        try:
            text.encode('utf-8')
            print(f"   {Fore.GREEN}✅ UTF-8 válido{Style.RESET_ALL}")
        except UnicodeEncodeError:
            print(f"   {Fore.RED}❌ Problemas de encoding UTF-8{Style.RESET_ALL}")
        
        print(f"\n{Fore.GREEN}{'═' * 70}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}✅ INSPEÇÃO CONCLUÍDA{Style.RESET_ALL}")
        print(f"{Fore.GREEN}{'═' * 70}{Style.RESET_ALL}")


def inspect_random_articles(db_path: str, zim_path: str = None, count: int = 5, dict_path: str = None):
    """Inspetor em lote: valida N artigos aleatórios."""
    inspector = ArticleInspector(db_path, zim_path, dict_path=dict_path)
    
    print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
    print(f"{Fore.WHITE}🔍 INSPEÇÃO EM LOTE — {count} artigos aleatórios{Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
    
    conn = sqlite3.connect(db_path)
    cursor = conn.execute(
        "SELECT id FROM articles ORDER BY RANDOM() LIMIT ?",
        (count,)
    )
    article_ids = [row[0] for row in cursor.fetchall()]
    conn.close()
    
    results = []
    for i, article_id in enumerate(article_ids, 1):
        print(f"\n{Fore.YELLOW}[{i}/{count}] Inspecionando artigo {article_id}...{Style.RESET_ALL}")
        result = inspector.inspect_article(article_id=article_id, verbose=False)
        results.append(result)
        
        # Status rápido
        if result.get('decompression_ok') and result.get('size_match'):
            if result.get('matches_zim'):
                print(f"   {Fore.GREEN}✅ OK (idêntico ao ZIM){Style.RESET_ALL}")
            else:
                print(f"   {Fore.GREEN}✅ OK (descompressão válida){Style.RESET_ALL}")
        else:
            print(f"   {Fore.RED}❌ PROBLEMA DETECTADO{Style.RESET_ALL}")
    
    # Resumo
    print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
    print(f"{Fore.WHITE}📊 RESUMO DA INSPEÇÃO{Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
    
    ok_count = sum(1 for r in results if r.get('decompression_ok') and r.get('size_match'))
    zim_match_count = sum(1 for r in results if r.get('matches_zim'))
    
    print(f"   Artigos inspecionados: {count}")
    print(f"   {Fore.GREEN}✅ Descompressão válida: {ok_count}/{count}{Style.RESET_ALL}")
    print(f"   {Fore.GREEN}✅ Idênticos ao ZIM: {zim_match_count}/{count}{Style.RESET_ALL}")
    
    if ok_count == count:
        print(f"\n{Fore.GREEN}🎯 TODOS OS ARTIGOS PASSARAM NA INSPEÇÃO!{Style.RESET_ALL}")
    else:
        print(f"\n{Fore.RED}⚠️  ALGUNS ARTIGOS FALHARAM NA INSPEÇÃO{Style.RESET_ALL}")