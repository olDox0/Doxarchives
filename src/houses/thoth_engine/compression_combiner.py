# src/houses/thoth_engine/compression_combiner.py
# -*- coding: utf-8 -*-
"""
Compression Combiner — Mede o ganho acumulativo de Skeleton + Dicionário.
Valida a hipótese: skeleton (1x) + content (Zstd+dict) = economia máxima.
"""
import re
import json
import hashlib
import zstandard as zstd
from pathlib import Path
from typing import List, Dict, Tuple
from dataclasses import dataclass, asdict
from utils.doxcolors import Fore, Style


# Regras de normalização (mesmas do skeleton_template.py)
NORMALIZATION_RULES = [
    (r'<title>.*?</title>', '<title>{{TITLE}}</title>'),
    (r'href="https://pt\.wikipedia\.org/wiki/[^"]*"', 'href="{{CANONICAL_URL}}"'),
    (r'returnto=[\w%]+', 'returnto={{PAGE}}'),
    (r'(page-)[\w%-]+', r'\1{{PAGE}}'),
    (r'(rootpage-)[\w%-]+', r'\1{{PAGE}}'),
    (r'"wgPageName":"[^"]*"', '"wgPageName":"{{VAR}}"'),
    (r'"wgTitle":"[^"]*"', '"wgTitle":"{{VAR}}"'),
    (r'"wgArticleId":\d+', '"wgArticleId":{{VAR}}'),
    (r'"wgCurRevisionId":\d+', '"wgCurRevisionId":{{VAR}}'),
    (r'"wgRevisionId":\d+', '"wgRevisionId":{{VAR}}'),
    (r'"wgRequestId":"[^"]*"', '"wgRequestId":"{{VAR}}"'),
    (r'"wgRelevantPageName":"[^"]*"', '"wgRelevantPageName":"{{VAR}}"'),
    (r'"wgRelevantArticleId":\d+', '"wgRelevantArticleId":{{VAR}}'),
    (r'"wgWikibaseItemId":"[^"]*"', '"wgWikibaseItemId":"{{VAR}}"'),
    (r'"wgWMEPageLength":\d+', '"wgWMEPageLength":{{VAR}}'),
    (r'"wgHostname":"[^"]*"', '"wgHostname":"{{VAR}}"'),
    (r'"wgBackendResponseTime":\d+', '"wgBackendResponseTime":{{VAR}}'),
    (r'"wgCategories":\[[^\]]*\]', '"wgCategories":[{{VAR}}]'),
    (r'content="https://upload\.wikimedia\.org[^"]*"', 'content="{{OG_IMAGE}}"'),
    (r'property="og:title" content="[^"]*"', 'property="og:title" content="{{OG_TITLE}}"'),
    (r'\d+ idiomas', '{{N}} idiomas'),
    (r'\d{1,2} de \w+ de \d{4}', '{{DATE}}'),
    (r'\d{1,2}h\d{2}min', '{{TIME}}'),
    (r'oldid=\d+', 'oldid={{VAR}}'),
    (r'revision id \d+', 'revision id {{VAR}}'),
    (r'timestamp \d{14}', 'timestamp {{VAR}}'),
    (r'generated at \d{14}', 'generated at {{VAR}}'),
    (r'Cached time: \d{14}', 'Cached time: {{VAR}}'),
    (r'Render ID [a-f0-9-]+', 'Render ID {{VAR}}'),
    (r'CPU time usage: [\d.]+ seconds', 'CPU time usage: {{VAR}} seconds'),
    (r'Real time usage: [\d.]+ seconds', 'Real time usage: {{VAR}} seconds'),
    (r'Lua time usage: [\d.]+/[\d.]+ seconds', 'Lua time usage: {{VAR}}'),
    (r'Lua memory usage: \d+/\d+ bytes', 'Lua memory usage: {{VAR}}'),
    (r'visited node count: \d+/\d+', 'visited node count: {{VAR}}'),
    (r'Revision size: \d+/\d+ bytes', 'Revision size: {{VAR}}'),
    (r'Post‐expand include size: \d+/\d+ bytes', 'Post‐expand include size: {{VAR}}'),
    (r'Template argument size: \d+/\d+ bytes', 'Template argument size: {{VAR}}'),
    (r'Highest expansion depth: \d+/\d+', 'Highest expansion depth: {{VAR}}'),
    (r'Unstrip post‐expand size: \d+/\d+ bytes', 'Unstrip post‐expand size: {{VAR}}'),
    (r'Parsed by [\w.-]+', 'Parsed by {{VAR}}'),
    (r'\d+\.\d+%\s+[\d.]+\s+\d+', '{{TIMING}}'),
    (r'"datePublished":"[^"]*"', '"datePublished":"{{VAR}}"'),
    (r'"dateModified":"[^"]*"', '"dateModified":"{{VAR}}"'),
    (r'"name":"[^"]*","url"', '"name":"{{VAR}}","url"'),
    (r'"headline":"[^"]*"', '"headline":"{{VAR}}"'),
    (r'"image":"[^"]*"', '"image":"{{VAR}}"'),
    (r'ptwiki:parsoid-pcache:\d+', 'ptwiki:parsoid-pcache:{{VAR}}'),
    (r'ptwiki:postproc-parsoid-pcache:\d+', 'ptwiki:postproc-parsoid-pcache:{{VAR}}'),
    (r'idhash:\d+', 'idhash:{{VAR}}'),
]

SKELETON_THRESHOLD = 0.25  # 25% para capturar CSS de templates


def normalize_line(line: str) -> str:
    result = line
    for pattern, replacement in NORMALIZATION_RULES:
        result = re.sub(pattern, replacement, result)
    return result


@dataclass
class CombineResult:
    total_articles: int
    total_original_bytes: int
    skeleton_bytes: int
    skeleton_stored_once_bytes: int
    content_bytes: int
    content_zstd_bytes: int
    content_zstd_dict_bytes: int
    semi_bytes: int
    total_combined_bytes: int
    savings_skeleton_only_pct: float
    savings_dict_only_pct: float
    savings_combined_pct: float
    skeleton_hash: str
    semi_zstd_bytes: int = 0  # NOVO


class CompressionCombiner:
    """Mede o ganho acumulativo de Skeleton + Dicionário."""

    def __init__(self, dict_path: str = None):
        self.dict_path = dict_path
        self.cctx_plain = zstd.ZstdCompressor(level=9)
        self.cctx_dict = None
        if dict_path and Path(dict_path).exists():
            with open(dict_path, 'rb') as f:
                dict_data = zstd.ZstdCompressionDict(f.read())
            self.cctx_dict = zstd.ZstdCompressor(level=9, dict_data=dict_data)

    def analyze(self, html_texts: List[str], verbose: bool = True) -> CombineResult:
        """Analisa HTMLs e mede ganho combinado."""
        total_articles = len(html_texts)
        if total_articles == 0:
            return None

        # 1. Normaliza e conta frequências
        from collections import Counter, defaultdict
        normalized_freq = Counter()
        normalized_sizes = defaultdict(list)
        article_lines = []

        for html in html_texts:
            lines = html.split('\n')
            norm_lines = []
            for line in lines:
                stripped = line.strip()
                if not stripped:
                    norm_lines.append(('', ''))
                    continue
                norm = normalize_line(stripped)
                norm_hash = hashlib.md5(norm.encode('utf-8')).hexdigest()[:12]
                normalized_freq[norm_hash] += 1
                normalized_sizes[norm_hash].append(len(stripped.encode('utf-8')))
                norm_lines.append((norm_hash, stripped))
            article_lines.append(norm_lines)

        # 2. Classifica linhas
        skeleton_hashes = set()
        semi_hashes = set()
        content_hashes = set()

        for norm_hash, freq in normalized_freq.items():
            pct = freq / total_articles
            if pct >= 0.85:
                skeleton_hashes.add(norm_hash)
            elif pct >= SKELETON_THRESHOLD:
                semi_hashes.add(norm_hash)
            else:
                content_hashes.add(norm_hash)

        # 3. Calcula bytes por categoria
        total_original = 0
        skeleton_bytes = 0
        semi_bytes = 0
        content_bytes = 0
        content_texts = []  # Textos content para compressão

        for norm_lines in article_lines:
            for norm_hash, original in norm_lines:
                if not original:
                    continue
                size = len(original.encode('utf-8'))
                total_original += size

                if norm_hash in skeleton_hashes:
                    skeleton_bytes += size
                elif norm_hash in semi_hashes:
                    semi_bytes += size
                else:
                    content_bytes += size
                    content_texts.append(original)

        # 4. Skeleton armazenado 1x (tamanho médio por linha)
        skeleton_stored_once = sum(
            sum(normalized_sizes[h]) / len(normalized_sizes[h])
            for h in skeleton_hashes
        )

        # 5. Comprime content com Zstd (sem e com dicionário)
        content_combined = '\n'.join(content_texts)
        content_bytes_raw = len(content_combined.encode('utf-8'))

        content_zstd = self.cctx_plain.compress(content_combined.encode('utf-8'))
        content_zstd_bytes = len(content_zstd)

        content_zstd_dict_bytes = content_zstd_bytes  # fallback
        if self.cctx_dict:
            content_zstd_dict = self.cctx_dict.compress(content_combined.encode('utf-8'))
            content_zstd_dict_bytes = len(content_zstd_dict)

        # 6. Calcula totais combinados
        semi_combined = '\n'.join([
            original for norm_lines in article_lines
            for norm_hash, original in norm_lines
            if norm_hash in semi_hashes and original
        ])
        semi_zstd = self.cctx_plain.compress(semi_combined.encode('utf-8'))
        semi_zstd_bytes = len(semi_zstd)

        total_combined = int(skeleton_stored_once) + semi_zstd_bytes + content_zstd_dict_bytes

        savings_skeleton = ((skeleton_bytes - skeleton_stored_once) / total_original * 100) if total_original > 0 else 0
        savings_dict = ((content_bytes_raw - content_zstd_dict_bytes) / total_original * 100) if total_original > 0 else 0
        savings_combined = ((total_original - total_combined) / total_original * 100) if total_original > 0 else 0

        # Hash do skeleton
        skeleton_content = '\n'.join(sorted(str(h) for h in skeleton_hashes))
        skeleton_hash = hashlib.sha256(skeleton_content.encode()).hexdigest()[:16]

        result = CombineResult(
            total_articles=total_articles,
            total_original_bytes=total_original,
            skeleton_bytes=skeleton_bytes,
            skeleton_stored_once_bytes=int(skeleton_stored_once),
            content_bytes=content_bytes,
            content_zstd_bytes=content_zstd_bytes,
            content_zstd_dict_bytes=content_zstd_dict_bytes,
            semi_bytes=semi_bytes,
            total_combined_bytes=total_combined,
            savings_skeleton_only_pct=savings_skeleton,
            savings_dict_only_pct=savings_dict,
            savings_combined_pct=savings_combined,
            skeleton_hash=skeleton_hash,
        )

        if verbose:
            self._print_report(result)

        return result

    def _print_report(self, r: CombineResult):
        print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🧅 RELATÓRIO DE GANHO ACUMULATIVO (Skeleton + Dicionário){Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")

        print(f"\n{Fore.YELLOW}📊 DADOS ORIGINAIS ({r.total_articles} artigos):{Style.RESET_ALL}")
        print(f"   📦 Total original       : {r.total_original_bytes / 1024:.1f} KB")

        print(f"\n{Fore.YELLOW}🦴 CAMADA SKELETON (armazenado 1x):{Style.RESET_ALL}")
        print(f"   📦 Repetido N vezes     : {r.skeleton_bytes / 1024:.1f} KB")
        print(f"   📦 Armazenado 1x        : {r.skeleton_stored_once_bytes / 1024:.1f} KB")
        print(f"   💰 Economia             : {Fore.GREEN}{r.savings_skeleton_only_pct:.1f}%{Style.RESET_ALL}")

        print(f"\n{Fore.YELLOW}📝 CAMADA CONTENT (Zstd + dicionário):{Style.RESET_ALL}")
        print(f"   📦 Content bruto        : {r.content_bytes / 1024:.1f} KB")
        print(f"   🗜️  Zstd (sem dict)     : {r.content_zstd_bytes / 1024:.1f} KB")
        print(f"   🗜️  Zstd (com dict)     : {r.content_zstd_dict_bytes / 1024:.1f} KB")
        print(f"   💰 Economia             : {Fore.GREEN}{r.savings_dict_only_pct:.1f}%{Style.RESET_ALL}")

        print(f"\n{Fore.YELLOW}🟡 CAMADA SEMI:{Style.RESET_ALL}")
        print(f"   📦 Semi (sem compressão): {r.semi_bytes / 1024:.1f} KB")

        print(f"\n{Fore.GREEN}{'═' * 70}{Style.RESET_ALL}")
        print(f"{Fore.GREEN}🏆 RESULTADO COMBINADO:{Style.RESET_ALL}")
        print(f"{Fore.GREEN}{'═' * 70}{Style.RESET_ALL}")
        print(f"   📦 Original             : {r.total_original_bytes / 1024:.1f} KB")
        print(f"   📦 Combinado            : {r.total_combined_bytes / 1024:.1f} KB")
        print(f"   💰 {Fore.GREEN}{Style.BRIGHT}ECONOMIA TOTAL        : {r.savings_combined_pct:.1f}%{Style.RESET_ALL}")
        print(f"   🔑 Skeleton hash        : {r.skeleton_hash}")

        print(f"\n{Fore.YELLOW}🟡 CAMADA SEMI (Zstd):{Style.RESET_ALL}")
        print(f"   📦 Semi bruto         : {r.semi_bytes / 1024:.1f} KB")
        print(f"   🗜️  Semi comprimido   : {r.semi_zstd_bytes / 1024:.1f} KB")

    def save_report(self, result: CombineResult, output_path: str):
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(asdict(result), f, indent=2, ensure_ascii=False)
        print(f"\n{Fore.GREEN}✅ Relatório salvo em: {output_path}{Style.RESET_ALL}")