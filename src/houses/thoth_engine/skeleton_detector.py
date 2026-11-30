# src/houses/thoth_engine/skeleton_detector.py
# -*- coding: utf-8 -*-
"""
Skeleton Detector — Identificação de Padrões Macro em Artigos ZIM.
Compara artigos, identifica o "esqueleto" comum e calcula deltas.
Compliance: PASC 6.4 (Well-Processing), ADR-003 (Layered Storage).
"""
import sqlite3
import zstandard as zstd
import hashlib
import json
from pathlib import Path
from collections import Counter, defaultdict
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass, field, asdict
from utils.doxcolors import Fore, Style


BLOCK_SIZE = 256  # Tamanho do bloco para comparação
SKELETON_THRESHOLD = 0.85  # 85% dos artigos devem ter o bloco para ser "skeleton"


@dataclass
class BlockInfo:
    """Informações de um bloco de dados."""
    block_hash: str
    block_index: int
    frequency: int  # Quantos artigos contêm este bloco
    frequency_pct: float  # % dos artigos
    is_skeleton: bool = False
    sample_content: str = ""  # Primeiros 80 chars para debug


@dataclass
class ArticleDelta:
    """Delta de um artigo em relação ao skeleton."""
    article_id: int
    title: str
    total_blocks: int
    skeleton_blocks: int
    unique_blocks: int
    similarity_pct: float  # % de similaridade com o skeleton
    delta_size_bytes: int  # Tamanho dos blocos únicos
    content_hash: str  # Hash do conteúdo completo


@dataclass
class SkeletonReport:
    """Relatório completo da detecção de skeleton."""
    total_articles_analyzed: int
    total_blocks_found: int
    skeleton_blocks: int
    skeleton_pct: float  # % dos blocos que são skeleton
    skeleton_size_bytes: int
    skeleton_hash: str  # Hash combinado do skeleton
    avg_article_size: int
    avg_similarity_pct: float
    potential_savings_bytes: int
    potential_savings_pct: float
    outliers: List[Dict] = field(default_factory=list)  # Artigos mais diferentes
    conformists: List[Dict] = field(default_factory=list)  # Artigos mais parecidos
    block_distribution: Dict = field(default_factory=dict)


class SkeletonDetector:
    """Motor de detecção de skeleton por comparação de blocos."""

    def __init__(self, db_path: str, dict_path: str = None):
        self.db_path = db_path
        self.dict_path = dict_path
        self.dctx = self._build_decompressor()

    def _build_decompressor(self) -> zstd.ZstdDecompressor:
        """Cria descompressor com dicionário se disponível."""
        if self.dict_path and Path(self.dict_path).exists():
            with open(self.dict_path, 'rb') as f:
                dict_data = zstd.ZstdCompressionDict(f.read())
            return zstd.ZstdDecompressor(dict_data=dict_data)
        return zstd.ZstdDecompressor()

    def detect(self, samples: int = 100, verbose: bool = True) -> SkeletonReport:
        """
        Executa a detecção de skeleton.

        Estratégia:
        1. Extrai N artigos aleatórios
        2. Divide cada artigo em blocos de BLOCK_SIZE bytes
        3. Calcula hash de cada bloco
        4. Identifica blocos que aparecem em >= SKELETON_THRESHOLD dos artigos
        5. Calcula delta (diferença) de cada artigo vs skeleton
        """
        if verbose:
            print(f"\n{Fore.CYAN}🦴 [SKELETON DETECTOR] Iniciando análise...{Style.RESET_ALL}")
            print(f"   📦 Banco: {Path(self.db_path).name}")
            print(f"   📊 Amostras: {samples}")
            print(f"   🧱 Bloco: {BLOCK_SIZE} bytes")
            print(f"   🎯 Threshold skeleton: {SKELETON_THRESHOLD*100:.0f}%")

        # 1. Extrai artigos
        articles = self._extract_articles(samples)
        if not articles:
            print(f"{Fore.RED}❌ Nenhum artigo extraído.{Style.RESET_ALL}")
            return None

        if verbose:
            print(f"\n   ✅ {len(articles)} artigos extraídos")

        # 2. Divide em blocos e calcula hashes
        block_frequency = Counter()  # hash -> frequência
        block_samples = {}  # hash -> conteúdo amostral
        article_blocks = {}  # article_id -> [hashes]
        article_sizes = {}  # article_id -> tamanho total

        for article_id, title, content in articles:
            content_bytes = content.encode('utf-8')
            article_sizes[article_id] = len(content_bytes)
            blocks = self._split_into_blocks(content_bytes)
            hashes = []

            for block_idx, block in enumerate(blocks):
                block_hash = hashlib.md5(block).hexdigest()[:12]
                block_frequency[block_hash] += 1
                hashes.append(block_hash)

                if block_hash not in block_samples:
                    block_samples[block_hash] = block[:80].decode('utf-8', errors='ignore')

            article_blocks[article_id] = hashes

        total_articles = len(articles)

        # 3. Identifica blocos skeleton (frequência >= threshold)
        skeleton_hashes = set()
        for block_hash, freq in block_frequency.items():
            if freq / total_articles >= SKELETON_THRESHOLD:
                skeleton_hashes.add(block_hash)

        if verbose:
            print(f"\n{Fore.YELLOW}📊 ESTATÍSTICAS DE BLOCOS:{Style.RESET_ALL}")
            print(f"   🧱 Blocos únicos encontrados: {len(block_frequency)}")
            print(f"   🦴 Blocos skeleton (>={SKELETON_THRESHOLD*100:.0f}%): {len(skeleton_hashes)}")
            print(f"   📝 Blocos de conteúdo: {len(block_frequency) - len(skeleton_hashes)}")

        # 4. Calcula delta de cada artigo
        deltas = []
        for article_id, title, content in articles:
            hashes = article_blocks[article_id]
            total_blocks = len(hashes)
            skel_count = sum(1 for h in hashes if h in skeleton_hashes)
            unique_count = total_blocks - skel_count
            similarity = (skel_count / total_blocks * 100) if total_blocks > 0 else 0
            delta_bytes = unique_count * BLOCK_SIZE

            content_hash = hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]

            deltas.append(ArticleDelta(
                article_id=article_id,
                title=title,
                total_blocks=total_blocks,
                skeleton_blocks=skel_count,
                unique_blocks=unique_count,
                similarity_pct=similarity,
                delta_size_bytes=delta_bytes,
                content_hash=content_hash
            ))

        # 5. Ordena por similaridade
        deltas.sort(key=lambda d: d.similarity_pct)

        # 6. Calcula métricas globais
        avg_size = sum(article_sizes.values()) / len(article_sizes) if article_sizes else 0
        avg_similarity = sum(d.similarity_pct for d in deltas) / len(deltas) if deltas else 0
        skeleton_size = len(skeleton_hashes) * BLOCK_SIZE
        total_content_size = sum(article_sizes.values())
        potential_savings = int(total_content_size * (1 - avg_similarity / 100))
        potential_savings_pct = (potential_savings / total_content_size * 100) if total_content_size > 0 else 0

        # Hash combinado do skeleton
        skeleton_combined = ''.join(sorted(skeleton_hashes))
        skeleton_hash = hashlib.sha256(skeleton_combined.encode()).hexdigest()[:16]

        # 7. Distribuição de similaridade
        distribution = defaultdict(int)
        for d in deltas:
            bucket = int(d.similarity_pct // 10) * 10
            distribution[f"{bucket}-{bucket+10}%"] += 1

        # 8. Monta relatório
        report = SkeletonReport(
            total_articles_analyzed=total_articles,
            total_blocks_found=len(block_frequency),
            skeleton_blocks=len(skeleton_hashes),
            skeleton_pct=(len(skeleton_hashes) / len(block_frequency) * 100) if block_frequency else 0,
            skeleton_size_bytes=skeleton_size,
            skeleton_hash=skeleton_hash,
            avg_article_size=int(avg_size),
            avg_similarity_pct=avg_similarity,
            potential_savings_bytes=potential_savings,
            potential_savings_pct=potential_savings_pct,
            outliers=[asdict(d) for d in deltas[:10]],  # 10 mais diferentes
            conformists=[asdict(d) for d in deltas[-10:]],  # 10 mais parecidos
            block_distribution=dict(distribution)
        )

        # 9. Imprime relatório
        if verbose:
            self._print_report(report, deltas)

        return report

    def _extract_articles(self, samples: int) -> List[Tuple[int, str, str]]:
        """Extrai artigos aleatórios do banco."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute(
            "SELECT id, title, compressed_content FROM articles ORDER BY RANDOM() LIMIT ?",
            (samples,)
        )

        articles = []
        for row in cursor:
            doc_id, title, compressed = row
            try:
                content = self.dctx.decompress(compressed).decode('utf-8', errors='ignore')
                articles.append((doc_id, title or f"Article_{doc_id}", content))
            except Exception:
                continue

        conn.close()
        return articles

    def _split_into_blocks(self, data: bytes) -> List[bytes]:
        """Divide dados em blocos de BLOCK_SIZE."""
        blocks = []
        for i in range(0, len(data), BLOCK_SIZE):
            blocks.append(data[i:i + BLOCK_SIZE])
        return blocks

    def _print_report(self, report: SkeletonReport, deltas: List[ArticleDelta]):
        """Imprime o relatório formatado."""
        print(f"\n{Fore.CYAN}{'═'*70}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🦴 RELATÓRIO DE SKELETON DETECTION{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═'*70}{Style.RESET_ALL}")

        print(f"\n{Fore.YELLOW}📊 MÉTRICAS GLOBAIS:{Style.RESET_ALL}")
        print(f"   📄 Artigos analisados    : {report.total_articles_analyzed}")
        print(f"   🧱 Blocos únicos         : {report.total_blocks_found}")
        print(f"   🦴 Blocos skeleton       : {report.skeleton_blocks} ({report.skeleton_pct:.1f}%)")
        print(f"   📏 Tamanho do skeleton   : {report.skeleton_size_bytes / 1024:.1f} KB")
        print(f"   🔑 Hash do skeleton      : {report.skeleton_hash}")
        print(f"   📐 Tamanho médio/artigo  : {report.avg_article_size / 1024:.1f} KB")
        print(f"   📈 Similaridade média    : {report.avg_similarity_pct:.1f}%")

        print(f"\n{Fore.GREEN}💰 ECONOMIA POTENCIAL:{Style.RESET_ALL}")
        print(f"   📦 Economia estimada     : {report.potential_savings_bytes / 1024 / 1024:.2f} MB")
        print(f"   📊 Redução percentual    : {report.potential_savings_pct:.1f}%")
        print(f"   💡 Estratégia: Armazenar skeleton 1x + delta por artigo")

        print(f"\n{Fore.YELLOW}📈 DISTRIBUIÇÃO DE SIMILARIDADE:{Style.RESET_ALL}")
        for bucket, count in sorted(report.block_distribution.items()):
            bar = '█' * count + '░' * (report.total_articles_analyzed - count)
            bar = bar[:50]
            print(f"   {bucket:>10} : {bar} ({count})")

        print(f"\n{Fore.RED}🔴 TOP 10 OUTLIERS (mais diferentes do skeleton):{Style.RESET_ALL}")
        print(f"   {'ID':<8} {'Sim%':>6} {'Delta':>8} {'Título'}")
        print(f"   {'-'*60}")
        for d in report.outliers:
            print(f"   {d['article_id']:<8} {d['similarity_pct']:>5.1f}% {d['delta_size_bytes']/1024:>6.1f}KB {d['title'][:35]}")

        print(f"\n{Fore.GREEN}🟢 TOP 10 CONFORMISTS (mais parecidos com skeleton):{Style.RESET_ALL}")
        print(f"   {'ID':<8} {'Sim%':>6} {'Delta':>8} {'Título'}")
        print(f"   {'-'*60}")
        for d in report.conformists:
            print(f"   {d['article_id']:<8} {d['similarity_pct']:>5.1f}% {d['delta_size_bytes']/1024:>6.1f}KB {d['title'][:35]}")

        print(f"\n{Fore.CYAN}{'═'*70}{Style.RESET_ALL}")

    def save_report(self, report: SkeletonReport, output_path: str):
        """Salva o relatório em JSON."""
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(asdict(report), f, indent=2, ensure_ascii=False)
        print(f"\n{Fore.GREEN}✅ Relatório salvo em: {output_path}{Style.RESET_ALL}")
