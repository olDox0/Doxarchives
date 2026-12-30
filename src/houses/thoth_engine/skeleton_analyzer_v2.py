# src/houses/thoth_engine/skeleton_analyzer_v2.py
# -*- coding: utf-8 -*-
"""
Skeleton Analyzer v2 — Análise de Similaridade por Tokens.
Usa MinHash/Jaccard para identificar clusters de artigos similares.
Tolerante a deslocamentos e variações (não depende de blocos fixos).
"""
import sqlite3
import zstandard as zstd
import hashlib
import json
import re
from pathlib import Path
from collections import defaultdict
from typing import List, Dict, Tuple, Set
from dataclasses import dataclass, field, asdict
from utils.doxcolors import Fore, Style


@dataclass
class ArticleTokens:
    """Representação tokenizada de um artigo."""
    article_id: int
    title: str
    tokens: Set[str]  # Conjunto de tokens únicos
    token_count: int  # Total de tokens (com repetição)
    size_bytes: int


@dataclass
class SimilarityPair:
    """Par de artigos com similaridade calculada."""
    id_a: int
    id_b: int
    title_a: str
    title_b: str
    jaccard: float  # Similaridade Jaccard (0.0 - 1.0)
    shared_tokens: int
    total_tokens_a: int
    total_tokens_b: int


@dataclass
class ArticleCluster:
    """Cluster de artigos similares."""
    cluster_id: int
    articles: List[int]
    avg_similarity: float
    common_tokens: Set[str] = field(default_factory=set)
    total_size_bytes: int = 0
    potential_savings_bytes: int = 0


class SkeletonAnalyzerV2:
    """Analisador de similaridade por tokens com MinHash."""

    # Tokens de stop words (PT + EN) — ignorados na análise
    STOP_WORDS = {
        'a', 'o', 'e', 'de', 'da', 'do', 'das', 'dos', 'em', 'um', 'uma',
        'para', 'com', 'por', 'que', 'se', 'os', 'as', 'no', 'na', 'nos',
        'nas', 'ao', 'à', 'aos', 'às', 'pelo', 'pela', 'pelos', 'pelas',
        'the', 'and', 'of', 'to', 'in', 'is', 'it', 'for', 'on', 'are',
        'was', 'were', 'be', 'been', 'being', 'have', 'has', 'had',
        'this', 'that', 'these', 'those', 'with', 'from', 'at', 'by',
        'an', 'or', 'not', 'but', 'if', 'then', 'than', 'so', 'such',
    }

    def __init__(self, db_path: str, dict_path: str = None):
        self.db_path = db_path
        self.dict_path = dict_path
        self.dctx = self._build_decompressor()

    def _build_decompressor(self) -> zstd.ZstdDecompressor:
        if self.dict_path and Path(self.dict_path).exists():
            with open(self.dict_path, 'rb') as f:
                dict_data = zstd.ZstdCompressionDict(f.read())
            return zstd.ZstdDecompressor(dict_data=dict_data)
        return zstd.ZstdDecompressor()

    def _tokenize(self, text: str) -> Set[str]:
        """Tokeniza texto em palavras, removendo stop words."""
        # Extrai palavras (mínimo 3 chars)
        words = re.findall(r'\b[a-zA-ZÀ-ÿ]{3,}\b', text.lower())
        # Remove stop words
        return {w for w in words if w not in self.STOP_WORDS}

    def _tokenize_with_ngrams(self, text: str, n: int = 3) -> Set[str]:
        """Tokeniza com n-grams de caracteres para capturar padrões parciais."""
        words = re.findall(r'\b[a-zA-ZÀ-ÿ]{3,}\b', text.lower())
        tokens = set()
        for word in words:
            if word in self.STOP_WORDS:
                continue
            tokens.add(word)
            # Adiciona n-grams para capturar similaridade parcial
            if len(word) >= n:
                for i in range(len(word) - n + 1):
                    tokens.add(f"_{word[i:i+n]}_")
        return tokens

    def extract_articles(self, samples: int = 200) -> List[ArticleTokens]:
        """Extrai e tokeniza artigos do banco."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute(
            "SELECT id, title, compressed_content, raw_size FROM articles ORDER BY RANDOM() LIMIT ?",
            (samples,)
        )

        articles = []
        for row in cursor:
            doc_id, title, compressed, raw_size = row
            try:
                text = self.dctx.decompress(compressed).decode('utf-8', errors='ignore')
                tokens = self._tokenize(text)
                articles.append(ArticleTokens(
                    article_id=doc_id,
                    title=title or f"Article_{doc_id}",
                    tokens=tokens,
                    token_count=len(tokens),
                    size_bytes=raw_size or len(text.encode('utf-8'))
                ))
            except Exception:
                continue

        conn.close()
        return articles

    def jaccard_similarity(self, set_a: Set[str], set_b: Set[str]) -> float:
        """Calcula similaridade Jaccard entre dois conjuntos."""
        if not set_a or not set_b:
            return 0.0
        intersection = len(set_a & set_b)
        union = len(set_a | set_b)
        return intersection / union if union > 0 else 0.0

    def find_similar_pairs(self, articles: List[ArticleTokens],
                           threshold: float = 0.3) -> List[SimilarityPair]:
        """Encontra pares de artigos com similaridade acima do threshold."""
        pairs = []
        n = len(articles)

        for i in range(n):
            for j in range(i + 1, n):
                a = articles[i]
                b = articles[j]

                # Otimização: se a diferença de tamanho de tokens é muito grande,
                # a similaridade Jaccard será baixa
                if a.token_count > 0 and b.token_count > 0:
                    size_ratio = min(a.token_count, b.token_count) / max(a.token_count, b.token_count)
                    if size_ratio < 0.2:
                        continue  # Skip: tamanhos muito diferentes

                jaccard = self.jaccard_similarity(a.tokens, b.tokens)

                if jaccard >= threshold:
                    shared = len(a.tokens & b.tokens)
                    pairs.append(SimilarityPair(
                        id_a=a.article_id,
                        id_b=b.article_id,
                        title_a=a.title,
                        title_b=b.title,
                        jaccard=jaccard,
                        shared_tokens=shared,
                        total_tokens_a=a.token_count,
                        total_tokens_b=b.token_count
                    ))

        # Ordena por similaridade decrescente
        pairs.sort(key=lambda p: p.jaccard, reverse=True)
        return pairs

    def build_clusters(self, articles: List[ArticleTokens],
                       pairs: List[SimilarityPair],
                       min_similarity: float = 0.3) -> List[ArticleCluster]:
        """Constrói clusters de artigos similares usando Union-Find."""
        # Union-Find
        parent = {a.article_id: a.article_id for a in articles}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(x, y):
            px, py = find(x), find(y)
            if px != py:
                parent[px] = py

        # Une artigos similares
        for pair in pairs:
            if pair.jaccard >= min_similarity:
                union(pair.id_a, pair.id_b)

        # Agrupa por cluster
        clusters_map = defaultdict(list)
        for a in articles:
            root = find(a.article_id)
            clusters_map[root].append(a)

        # Constrói objetos de cluster
        clusters = []
        article_map = {a.article_id: a for a in articles}

        for cluster_id, (root, members) in enumerate(clusters_map.items()):
            if len(members) < 2:
                continue  # Clusters com 1 artigo não são interessantes

            # Calcula tokens comuns (interseção de todos)
            common = members[0].tokens.copy()
            for m in members[1:]:
                common &= m.tokens

            # Calcula similaridade média
            similarities = []
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    sim = self.jaccard_similarity(members[i].tokens, members[j].tokens)
                    similarities.append(sim)

            avg_sim = sum(similarities) / len(similarities) if similarities else 0

            # Estima economia potencial
            total_size = sum(m.size_bytes for m in members)
            # Skeleton ≈ tamanho médio dos tokens comuns
            # Delta ≈ diferença entre cada artigo e o skeleton
            avg_token_size = 6  # ~6 bytes por token em média
            skeleton_size = len(common) * avg_token_size
            delta_size = sum((m.token_count - len(common)) * avg_token_size for m in members)
            potential_savings = total_size - (skeleton_size + delta_size)

            clusters.append(ArticleCluster(
                cluster_id=cluster_id,
                articles=[m.article_id for m in members],
                avg_similarity=avg_sim,
                common_tokens=common,
                total_size_bytes=total_size,
                potential_savings_bytes=max(0, potential_savings)
            ))

        # Ordena por tamanho (maior potencial de economia primeiro)
        clusters.sort(key=lambda c: c.total_size_bytes, reverse=True)
        return clusters

    def analyze(self, samples: int = 200, threshold: float = 0.3,
                verbose: bool = True) -> Dict:
        """Executa análise completa de similaridade."""
        if verbose:
            print(f"\n{Fore.CYAN}🔬 [SKELETON ANALYZER v2] Análise de Similaridade por Tokens{Style.RESET_ALL}")
            print(f"   📦 Banco: {Path(self.db_path).name}")
            print(f"   📊 Amostras: {samples}")
            print(f"   🎯 Threshold Jaccard: {threshold}")

        # 1. Extrai e tokeniza
        articles = self.extract_articles(samples)
        if verbose:
            print(f"\n   ✅ {len(articles)} artigos tokenizados")
            avg_tokens = sum(a.token_count for a in articles) / len(articles) if articles else 0
            print(f"   📝 Tokens únicos médios: {avg_tokens:.0f}")

        # 2. Encontra pares similares
        pairs = self.find_similar_pairs(articles, threshold)
        if verbose:
            print(f"\n{Fore.YELLOW}📊 PARES SIMILARES (Jaccard >= {threshold}):{Style.RESET_ALL}")
            print(f"   🔗 Pares encontrados: {len(pairs)}")

            if pairs:
                print(f"\n   {'ID_A':<8} {'ID_B':<8} {'Jaccard':>8} {'Shared':>8} {'Title A':<25} {'Title B'}")
                print(f"   {'-'*85}")
                for p in pairs[:20]:
                    print(f"   {p.id_a:<8} {p.id_b:<8} {p.jaccard:>7.1%} {p.shared_tokens:>8} "
                          f"{p.title_a[:24]:<25} {p.title_b[:24]}")

        # 3. Constrói clusters
        clusters = self.build_clusters(articles, pairs, threshold)
        if verbose:
            print(f"\n{Fore.YELLOW}📊 CLUSTERS DE ARTIGOS SIMILARES:{Style.RESET_ALL}")
            print(f"   🏘️  Clusters encontrados: {len(clusters)}")

            total_savings = 0
            for c in clusters[:10]:
                total_savings += c.potential_savings_bytes
                print(f"\n   {Fore.GREEN}Cluster #{c.cluster_id}{Style.RESET_ALL}: "
                      f"{len(c.articles)} artigos | "
                      f"Sim média: {c.avg_similarity:.1%} | "
                      f"Tokens comuns: {len(c.common_tokens)} | "
                      f"Size: {c.total_size_bytes/1024:.1f}KB | "
                      f"Economia: {c.potential_savings_bytes/1024:.1f}KB")

                # Mostra alguns artigos do cluster
                for aid in c.articles[:3]:
                    art = next((a for a in articles if a.article_id == aid), None)
                    if art:
                        print(f"      • [{aid}] {art.title[:40]} ({art.token_count} tokens)")

            print(f"\n{Fore.GREEN}💰 ECONOMIA POTENCIAL TOTAL:{Style.RESET_ALL}")
            print(f"   📦 Economia estimada: {total_savings/1024/1024:.2f} MB")
            print(f"   📊 Artigos em clusters: {sum(len(c.articles) for c in clusters)}")

        # 4. Análise de tokens mais comuns (macro patterns)
        if verbose:
            print(f"\n{Fore.YELLOW}🔝 TOKENS MAIS COMUNS (Macro Patterns):{Style.RESET_ALL}")
            token_freq = defaultdict(int)
            for a in articles:
                for t in a.tokens:
                    token_freq[t] += 1

            # Tokens que aparecem em >50% dos artigos
            common_threshold = len(articles) * 0.5
            macro_tokens = [(t, f) for t, f in token_freq.items()
                           if f >= common_threshold and not t.startswith('_')]
            macro_tokens.sort(key=lambda x: x[1], reverse=True)

            print(f"   📝 Tokens em >{int(common_threshold)} artigos: {len(macro_tokens)}")
            for token, freq in macro_tokens[:30]:
                pct = freq / len(articles) * 100
                print(f"      {token:<30} {freq:>4}x ({pct:.0f}%)")

        return {
            'articles_analyzed': len(articles),
            'similar_pairs': len(pairs),
            'clusters': len(clusters),
            'articles_in_clusters': sum(len(c.articles) for c in clusters),
            'total_potential_savings_bytes': sum(c.potential_savings_bytes for c in clusters),
            'top_pairs': [asdict(p) for p in pairs[:20]],
            'clusters_detail': [
                {
                    'cluster_id': c.cluster_id,
                    'articles': c.articles,
                    'avg_similarity': c.avg_similarity,
                    'common_tokens_count': len(c.common_tokens),
                    'total_size_bytes': c.total_size_bytes,
                    'potential_savings_bytes': c.potential_savings_bytes
                }
                for c in clusters
            ]
        }

    def save_report(self, report: Dict, output_path: str):
        """Salva relatório em JSON."""
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        print(f"\n{Fore.GREEN}✅ Relatório salvo em: {output_path}{Style.RESET_ALL}")