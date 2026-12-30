# src/houses/thoth_engine/skeleton_line_analyzer.py
# -*- coding: utf-8 -*-
"""
Skeleton Line Analyzer — Identificação de Skeleton por Comparação Linha-a-Linha.
Estratégia Tier-Delta: cada linha é classificada como SKELETON ou CONTENT.
"""
import sqlite3
import zstandard as zstd
import hashlib
import json
import re
from pathlib import Path
from collections import Counter, defaultdict
from typing import List, Dict, Tuple, Set
from dataclasses import dataclass, field, asdict
from utils.doxcolors import Fore, Style


@dataclass
class LineClassification:
    """Classificação de uma linha."""
    line_number: int
    content_hash: str
    frequency: int  # Quantos artigos têm esta linha exata
    frequency_pct: float
    is_skeleton: bool
    category: str  # 'skeleton', 'semi-skeleton', 'content'
    sample: str  # Primeiros 80 chars


@dataclass
class SkeletonProfile:
    """Perfil completo do skeleton detectado."""
    total_articles: int
    total_lines_analyzed: int
    skeleton_lines: int
    semi_skeleton_lines: int
    content_lines: int
    skeleton_bytes: int
    content_bytes: int
    skeleton_pct: float  # % do total que é skeleton
    potential_savings_bytes: int
    potential_savings_pct: float
    skeleton_hash: str
    line_classifications: List[Dict] = field(default_factory=list)


class SkeletonLineAnalyzer:
    """
    Analisador de Skeleton por comparação linha-a-linha.
    
    Estratégia:
    1. Extrai N artigos (HTML bruto ou texto limpo)
    2. Divide cada artigo em linhas
    3. Para cada linha, calcula hash e frequência
    4. Classifica: SKELETON (>=85%), SEMI (50-85%), CONTENT (<50%)
    5. Calcula economia potencial
    """
    
    SKELETON_THRESHOLD = 0.85   # >= 85% dos artigos = skeleton
    SEMI_THRESHOLD = 0.50       # 50-85% = semi-skeleton
    
    def __init__(self, db_path: str, dict_path: str = None):
        self.db_path = db_path
        self.dict_path = dict_path
        self.dctx = self._build_decompressor()
    
    def _build_decompressor(self):
        if self.dict_path and Path(self.dict_path).exists():
            with open(self.dict_path, 'rb') as f:
                return zstd.ZstdDecompressor(dict_data=zstd.ZstdCompressionDict(f.read()))
        return zstd.ZstdDecompressor()
    
    def analyze_from_db(self, samples: int = 50, verbose: bool = True) -> SkeletonProfile:
        """Analisa artigos do banco (texto já processado)."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute(
            "SELECT id, title, compressed_content FROM articles ORDER BY RANDOM() LIMIT ?",
            (samples,)
        )
        
        articles_lines = []  # Lista de listas de linhas
        article_ids = []
        
        for row in cursor:
            doc_id, title, compressed = row
            try:
                text = self.dctx.decompress(compressed).decode('utf-8', errors='ignore')
                lines = text.split('\n')
                articles_lines.append(lines)
                article_ids.append(doc_id)
            except Exception:
                continue
        
        conn.close()
        
        if verbose:
            print(f"\n{Fore.CYAN}🦴 [SKELETON LINE ANALYZER] Análise Linha-a-Linha{Style.RESET_ALL}")
            print(f"   📦 Banco: {Path(self.db_path).name}")
            print(f"   📊 Artigos analisados: {len(articles_lines)}")
            avg_lines = sum(len(a) for a in articles_lines) / len(articles_lines) if articles_lines else 0
            print(f"   📝 Média de linhas/artigo: {avg_lines:.0f}")
        
        return self._analyze_lines(articles_lines, article_ids, verbose)
    
    def analyze_from_html_files(self, html_dir: str, samples: int = 50, verbose: bool = True) -> SkeletonProfile:
        """Analisa arquivos HTML brutos (para validar com ZIM original)."""
        html_path = Path(html_dir)
        html_files = sorted(html_path.glob("*.html"))[:samples]
        
        articles_lines = []
        article_ids = []
        
        for i, html_file in enumerate(html_files):
            try:
                text = html_file.read_text(encoding='utf-8', errors='ignore')
                lines = text.split('\n')
                articles_lines.append(lines)
                article_ids.append(i)
            except Exception:
                continue
        
        if verbose:
            print(f"\n{Fore.CYAN}🦴 [SKELETON LINE ANALYZER] Análise de HTML Bruto{Style.RESET_ALL}")
            print(f"   📂 Diretório: {html_dir}")
            print(f"   📊 Arquivos analisados: {len(articles_lines)}")
        
        return self._analyze_lines(articles_lines, article_ids, verbose)
    
    def analyze_from_raw_html(self, html_texts: List[str], verbose: bool = True) -> SkeletonProfile:
        """Analisa lista de strings HTML diretamente (HTML bruto do ZIM)."""
        articles_lines = [text.split('\n') for text in html_texts]
        article_ids = list(range(len(html_texts)))

        if verbose:
            avg_lines = sum(len(a) for a in articles_lines) / len(articles_lines)
            print(f"\n{Fore.CYAN}🦴 [SKELETON LINE ANALYZER] Análise de HTML Bruto{Style.RESET_ALL}")
            print(f"   📊 Artigos: {len(articles_lines)}")
            print(f"   📝 Média de linhas/artigo: {avg_lines:.0f}")

        return self._analyze_lines(articles_lines, article_ids, verbose)
    
    def _analyze_lines(self, articles_lines: List[List[str]], 
                       article_ids: List[int], verbose: bool) -> SkeletonProfile:
        """Core: análise linha-a-linha com classificação por frequência."""
        
        total_articles = len(articles_lines)
        if total_articles == 0:
            return None
        
        # 1. Para cada posição de linha, coleta hashes
        # Estratégia: alinhar por posição (linha 0 com linha 0, etc.)
        max_lines = max(len(a) for a in articles_lines)
        
        # Hash de cada linha em cada artigo
        line_hashes = {}  # hash -> count
        line_positions = defaultdict(list)  # hash -> [posições onde aparece]
        line_samples = {}  # hash -> sample text
        line_sizes = {}  # hash -> tamanho em bytes
        
        for article_idx, lines in enumerate(articles_lines):
            for line_idx, line in enumerate(lines):
                stripped = line.strip()
                if not stripped:
                    continue  # Ignora linhas vazias
                
                line_hash = hashlib.md5(stripped.encode('utf-8')).hexdigest()[:12]
                line_hashes[line_hash] = line_hashes.get(line_hash, 0) + 1
                
                if line_hash not in line_samples:
                    line_samples[line_hash] = stripped[:80]
                    line_sizes[line_hash] = len(line.encode('utf-8'))
                
                line_positions[line_hash].append((article_idx, line_idx))
        
        # 2. Classifica cada linha única
        classifications = []
        skeleton_hashes = set()
        semi_hashes = set()
        content_hashes = set()
        
        for line_hash, count in sorted(line_hashes.items(), key=lambda x: -x[1]):
            freq_pct = count / total_articles
            
            if freq_pct >= self.SKELETON_THRESHOLD:
                category = 'skeleton'
                skeleton_hashes.add(line_hash)
            elif freq_pct >= self.SEMI_THRESHOLD:
                category = 'semi-skeleton'
                semi_hashes.add(line_hash)
            else:
                category = 'content'
                content_hashes.add(line_hash)
            
            classifications.append(LineClassification(
                line_number=line_positions[line_hash][0][1],  # Primeira posição
                content_hash=line_hash,
                frequency=count,
                frequency_pct=freq_pct,
                is_skeleton=freq_pct >= self.SKELETON_THRESHOLD,
                category=category,
                sample=line_samples[line_hash]
            ))
        
        # 3. Calcula bytes
        skeleton_bytes = sum(line_sizes[h] * line_hashes[h] for h in skeleton_hashes)
        semi_bytes = sum(line_sizes[h] * line_hashes[h] for h in semi_hashes)
        content_bytes = sum(line_sizes[h] * line_hashes[h] for h in content_hashes)
        total_bytes = skeleton_bytes + semi_bytes + content_bytes
        
        # Economia: skeleton armazenado 1x em vez de N vezes
        skeleton_stored_once = sum(line_sizes[h] for h in skeleton_hashes)
        savings = skeleton_bytes - skeleton_stored_once
        
        # 4. Hash do skeleton (ordem canônica)
        skeleton_content = '\n'.join(
            line_samples[h] for h in sorted(skeleton_hashes)
        )
        skeleton_hash = hashlib.sha256(skeleton_content.encode()).hexdigest()[:16]
        
        # 5. Monta perfil
        profile = SkeletonProfile(
            total_articles=total_articles,
            total_lines_analyzed=sum(len(a) for a in articles_lines),
            skeleton_lines=len(skeleton_hashes),
            semi_skeleton_lines=len(semi_hashes),
            content_lines=len(content_hashes),
            skeleton_bytes=skeleton_bytes,
            content_bytes=content_bytes,
            skeleton_pct=(skeleton_bytes / total_bytes * 100) if total_bytes > 0 else 0,
            potential_savings_bytes=savings,
            potential_savings_pct=(savings / total_bytes * 100) if total_bytes > 0 else 0,
            skeleton_hash=skeleton_hash,
            line_classifications=[asdict(c) for c in classifications[:100]]  # Top 100
        )
        
        # 6. Imprime relatório
        if verbose:
            self._print_report(profile, classifications)
        
        return profile
    
    def _print_report(self, profile: SkeletonProfile, classifications: List[LineClassification]):
        """Imprime relatório formatado."""
        print(f"\n{Fore.CYAN}{'═'*70}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🦴 RELATÓRIO DE SKELETON (Line-by-Line){Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═'*70}{Style.RESET_ALL}")
        
        print(f"\n{Fore.YELLOW}📊 MÉTRICAS GLOBAIS:{Style.RESET_ALL}")
        print(f"   📄 Artigos analisados     : {profile.total_articles}")
        print(f"   📝 Total de linhas        : {profile.total_lines_analyzed}")
        print(f"   🦴 Linhas SKELETON (≥85%) : {Fore.GREEN}{profile.skeleton_lines}{Style.RESET_ALL}")
        print(f"   🟡 Linhas SEMI (50-85%)   : {profile.semi_skeleton_lines}")
        print(f"   📝 Linhas CONTENT (<50%)  : {profile.content_lines}")
        
        print(f"\n{Fore.YELLOW}💾 DISTRIBUIÇÃO DE BYTES:{Style.RESET_ALL}")
        total = profile.skeleton_bytes + profile.content_bytes
        print(f"   🦴 Skeleton bytes         : {profile.skeleton_bytes/1024:.1f} KB ({profile.skeleton_pct:.1f}%)")
        print(f"   📝 Content bytes          : {profile.content_bytes/1024:.1f} KB ({100-profile.skeleton_pct:.1f}%)")
        
        print(f"\n{Fore.GREEN}💰 ECONOMIA POTENCIAL:{Style.RESET_ALL}")
        print(f"   📦 Economia (skeleton 1x) : {profile.potential_savings_bytes/1024:.1f} KB")
        print(f"   📊 Redução percentual     : {Fore.GREEN}{profile.potential_savings_pct:.1f}%{Style.RESET_ALL}")
        print(f"   🔑 Skeleton hash          : {profile.skeleton_hash}")
        
        # Top 20 linhas skeleton
        skeleton_lines = [c for c in classifications if c.category == 'skeleton']
        print(f"\n{Fore.YELLOW}🔝 TOP 20 LINHAS SKELETON (mais frequentes):{Style.RESET_ALL}")
        print(f"   {'Freq':>5} {'%':>5} {'Pos':>5}  {'Conteúdo'}")
        print(f"   {'-'*65}")
        for c in skeleton_lines[:20]:
            print(f"   {c.frequency:>5} {c.frequency_pct*100:>4.0f}% {c.line_number:>5}  {c.sample[:55]}")
        
        # Top 10 linhas content (únicas)
        content_lines = [c for c in classifications if c.category == 'content']
        content_lines.sort(key=lambda x: x.frequency)
        print(f"\n{Fore.YELLOW}📝 TOP 10 LINHAS CONTENT (mais únicas):{Style.RESET_ALL}")
        print(f"   {'Freq':>5} {'%':>5} {'Pos':>5}  {'Conteúdo'}")
        print(f"   {'-'*65}")
        for c in content_lines[:10]:
            print(f"   {c.frequency:>5} {c.frequency_pct*100:>4.0f}% {c.line_number:>5}  {c.sample[:55]}")
    
    def save_profile(self, profile: SkeletonProfile, output_path: str):
        """Salva perfil em JSON."""
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(asdict(profile), f, indent=2, ensure_ascii=False)
        print(f"\n{Fore.GREEN}✅ Perfil salvo em: {output_path}{Style.RESET_ALL}")
    
    def extract_skeleton_template(self, articles_lines: List[List[str]], 
                                   profile: SkeletonProfile) -> str:
        """
        Extrai o template skeleton (linhas que aparecem em 85%+ dos artigos).
        Retorna o skeleton como string (armazenar 1x).
        """
        skeleton_hashes = set()
        for c in profile.line_classifications:
            if c['category'] == 'skeleton':
                skeleton_hashes.add(c['content_hash'])
        
        # Reconstrói o skeleton na ordem original (usando o primeiro artigo como referência)
        if not articles_lines:
            return ""
        
        reference = articles_lines[0]
        skeleton_lines = []
        
        for line in reference:
            stripped = line.strip()
            if not stripped:
                skeleton_lines.append("")
                continue
            
            line_hash = hashlib.md5(stripped.encode('utf-8')).hexdigest()[:12]
            if line_hash in skeleton_hashes:
                skeleton_lines.append(line)
            else:
                skeleton_lines.append("{{CONTENT_SLOT}}")
        
        return '\n'.join(skeleton_lines)
