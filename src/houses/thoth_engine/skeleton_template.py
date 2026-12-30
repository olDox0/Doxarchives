# src/houses/thoth_engine/skeleton_template.py
# -*- coding: utf-8 -*-
"""
Skeleton Template Engine — Identificação de Skeleton por Template Matching.
Normaliza linhas substituindo variáveis por {{VAR}}, depois agrupa por frequência.
Compliance: PASC 6.4 (Well-Processing), ADR-003 (Layered Storage).
"""
import re
import hashlib
import json
import sqlite3
import zstandard as zstd
from pathlib import Path
from collections import Counter, defaultdict
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass, field, asdict
from utils.doxcolors import Fore, Style


# ─────────────────────────────────────────────────────────
# NORMALIZAÇÃO: Substitui variáveis por {{VAR}}
# ─────────────────────────────────────────────────────────

# Ordem importa: padrões mais específicos primeiro
NORMALIZATION_RULES = [
    # Título da página
    # Blocos <style> com CSS de templates (conteúdo idêntico entre artigos)
    (r'<style data-mw-deduplicate="TemplateStyles:r\d+">', '<style data-mw-deduplicate="{{TEMPLATE_STYLE}}">'),
    # Linhas CSS gigantes de templates (normalizar o seletor, manter a estrutura)
    (r'\.mw-parser-output \.[a-z-]+\{[^}]*\}', '.mw-parser-output.{{CSS_RULE}}'),
    (r'<title>.*?</title>', '<title>{{TITLE}}</title>'),
    # URL canônica
    (r'href="https://pt\.wikipedia\.org/wiki/[^"]*"', 'href="{{CANONICAL_URL}}"'),
    # returnto= (nome da página em URLs)
    (r'returnto=[\w%]+', 'returnto={{PAGE}}'),
    # page- e rootpage- no body class
    (r'(page-)[\w%-]+', r'\1{{PAGE}}'),
    (r'(rootpage-)[\w%-]+', r'\1{{PAGE}}'),
    # wgPageName, wgTitle, wgArticleId, etc.
    (r'"wgPageName":"[^"]*"', '"wgPageName":"{{VAR}}"'),
    (r'"wgTitle":"[^"]*"', '"wgTitle":"{{VAR}}"'),
    (r'"wgArticleId":\d+', '"wgArticleId":{{VAR}}'),
    (r'"wgCurRevisionId":\d+', '"wgCurRevisionId":{{VAR}}'),
    (r'"wgRevisionId":\d+', '"wgRevisionId":{{VAR}}'),
    (r'"wgRequestId":"[^"]*"', '"wgRequestId":"{{VAR}}"'),
    (r'"wgRelevantPageName":"[^"]*"', '"wgRelevantPageName":"{{VAR}}"'),
    (r'"wgRelevantArticleId":\d+', '"wgRelevantArticleId":{{VAR}}'),
    (r'"wgWikibaseItemId":"[^"]*"', '"wgWikibaseItemId":"{{VAR}}"'),
    (r'"wgPageViewLanguage":"[^"]*"', '"wgPageViewLanguage":"{{VAR}}"'),
    (r'"wgPageContentLanguage":"[^"]*"', '"wgPageContentLanguage":"{{VAR}}"'),
    (r'"wgWMEPageLength":\d+', '"wgWMEPageLength":{{VAR}}'),
    (r'"wgHostname":"[^"]*"', '"wgHostname":"{{VAR}}"'),
    (r'"wgBackendResponseTime":\d+', '"wgBackendResponseTime":{{VAR}}'),
    # wgCategories (array variável)
    (r'"wgCategories":\[[^\]]*\]', '"wgCategories":[{{VAR}}]'),
    # og:image e og:title
    (r'content="https://upload\.wikimedia\.org[^"]*"', 'content="{{OG_IMAGE}}"'),
    (r'property="og:title" content="[^"]*"', 'property="og:title" content="{{OG_TITLE}}"'),
    # Números de idiomas
    (r'\d+ idiomas', '{{N}} idiomas'),
    # Datas em português
    (r'\d{1,2} de \w+ de \d{4}', '{{DATE}}'),
    (r'\d{1,2}h\d{2}min', '{{TIME}}'),
    # oldid= em URLs
    (r'oldid=\d+', 'oldid={{VAR}}'),
    # revision id em comentários HTML
    (r'revision id \d+', 'revision id {{VAR}}'),
    # Timestamps em comentários
    (r'timestamp \d{14}', 'timestamp {{VAR}}'),
    (r'generated at \d{14}', 'generated at {{VAR}}'),
    (r'Cached time: \d{14}', 'Cached time: {{VAR}}'),
    # Render ID
    (r'Render ID [a-f0-9-]+', 'Render ID {{VAR}}'),
    # CPU/Real time usage
    (r'CPU time usage: [\d.]+ seconds', 'CPU time usage: {{VAR}} seconds'),
    (r'Real time usage: [\d.]+ seconds', 'Real time usage: {{VAR}} seconds'),
    (r'Lua time usage: [\d.]+/[\d.]+ seconds', 'Lua time usage: {{VAR}}'),
    (r'Lua memory usage: \d+/\d+ bytes', 'Lua memory usage: {{VAR}}'),
    # Preprocessor visited node count
    (r'visited node count: \d+/\d+', 'visited node count: {{VAR}}'),
    (r'Revision size: \d+/\d+ bytes', 'Revision size: {{VAR}}'),
    (r'Post‐expand include size: \d+/\d+ bytes', 'Post‐expand include size: {{VAR}}'),
    (r'Template argument size: \d+/\d+ bytes', 'Template argument size: {{VAR}}'),
    (r'Highest expansion depth: \d+/\d+', 'Highest expansion depth: {{VAR}}'),
    (r'Unstrip post‐expand size: \d+/\d+ bytes', 'Unstrip post‐expand size: {{VAR}}'),
    # Parsed by
    (r'Parsed by [\w.-]+', 'Parsed by {{VAR}}'),
    # Transclusion timing (números variáveis)
    (r'\d+\.\d+%\s+[\d.]+\s+\d+', '{{TIMING}}'),
    # JSON-LD (schema.org)
    (r'"datePublished":"[^"]*"', '"datePublished":"{{VAR}}"'),
    (r'"dateModified":"[^"]*"', '"dateModified":"{{VAR}}"'),
    (r'"name":"[^"]*","url"', '"name":"{{VAR}}","url"'),
    (r'"headline":"[^"]*"', '"headline":"{{VAR}}"'),
    (r'"image":"[^"]*"', '"image":"{{VAR}}"'),
    # Cache key com timestamp
    (r'ptwiki:parsoid-pcache:\d+', 'ptwiki:parsoid-pcache:{{VAR}}'),
    (r'ptwiki:postproc-parsoid-pcache:\d+', 'ptwiki:postproc-parsoid-pcache:{{VAR}}'),
    (r'idhash:\d+', 'idhash:{{VAR}}'),
]


def normalize_line(line: str) -> str:
    """Aplica todas as regras de normalização a uma linha."""
    result = line
    for pattern, replacement in NORMALIZATION_RULES:
        result = re.sub(pattern, replacement, result)
    return result


# ─────────────────────────────────────────────────────────
# MOTOR DE TEMPLATE MATCHING
# ─────────────────────────────────────────────────────────

@dataclass
class TemplateLine:
    """Uma linha normalizada com estatísticas."""
    normalized: str
    frequency: int
    frequency_pct: float
    category: str  # 'skeleton', 'semi', 'content'
    avg_original_len: float
    sample_original: str  # Exemplo da linha original


@dataclass
class TemplateReport:
    """Relatório completo do template matching."""
    total_articles: int
    total_lines: int
    total_unique_normalized: int
    skeleton_lines: int
    semi_lines: int
    content_lines: int
    skeleton_bytes: int
    semi_bytes: int
    content_bytes: int
    skeleton_pct: float
    skeleton_stored_once_bytes: int
    potential_savings_bytes: int
    potential_savings_pct: float
    skeleton_hash: str
    top_skeleton: List[Dict] = field(default_factory=list)
    top_content: List[Dict] = field(default_factory=list)


class SkeletonTemplateEngine:
    """Motor de identificação de skeleton por template matching."""

    SKELETON_THRESHOLD = 0.25   # Era 0.85 → agora 0.25
    SEMI_THRESHOLD = 0.10       # Era 0.50 → agora 0.10

    def __init__(self):
        pass

    def analyze(self, html_texts: List[str], verbose: bool = True) -> TemplateReport:
        """
        Analisa uma lista de HTMLs brutos e identifica o skeleton.

        Estratégia:
        1. Divide cada HTML em linhas
        2. Normaliza cada linha (substitui variáveis por {{VAR}})
        3. Conta frequência de cada linha normalizada
        4. Classifica: SKELETON (≥85%), SEMI (50-85%), CONTENT (<50%)
        """
        total_articles = len(html_texts)
        if total_articles == 0:
            return None

        # 1. Normaliza e conta
        normalized_freq = Counter()       # normalized_line -> count
        normalized_samples = {}           # normalized_line -> exemplo original
        normalized_sizes = defaultdict(list)  # normalized_line -> [tamanhos originais]

        total_lines = 0

        for html in html_texts:
            lines = html.split('\n')
            total_lines += len(lines)

            # Deduplica por artigo (uma linha pode aparecer 2x no mesmo artigo)
            seen_in_article = set()

            for line in lines:
                stripped = line.strip()
                if not stripped:
                    continue

                norm = normalize_line(stripped)
                norm_hash = hashlib.md5(norm.encode('utf-8')).hexdigest()[:12]

                if norm_hash not in seen_in_article:
                    normalized_freq[norm_hash] += 1
                    seen_in_article.add(norm_hash)

                if norm_hash not in normalized_samples:
                    normalized_samples[norm_hash] = stripped[:100]
                    normalized_sizes[norm_hash] = []

                normalized_sizes[norm_hash].append(len(stripped.encode('utf-8')))

        # 2. Classifica
        skeleton_hashes = set()
        semi_hashes = set()
        content_hashes = set()

        classifications = []

        for norm_hash, freq in normalized_freq.most_common():
            pct = freq / total_articles
            avg_size = sum(normalized_sizes[norm_hash]) / len(normalized_sizes[norm_hash])

            if pct >= self.SKELETON_THRESHOLD:
                cat = 'skeleton'
                skeleton_hashes.add(norm_hash)
            elif pct >= self.SEMI_THRESHOLD:
                cat = 'semi'
                semi_hashes.add(norm_hash)
            else:
                cat = 'content'
                content_hashes.add(norm_hash)

            classifications.append(TemplateLine(
                normalized=norm_hash,
                frequency=freq,
                frequency_pct=pct,
                category=cat,
                avg_original_len=avg_size,
                sample_original=normalized_samples[norm_hash]
            ))

        # 3. Calcula bytes
        skeleton_bytes = sum(
            sum(normalized_sizes[h]) for h in skeleton_hashes
        )
        semi_bytes = sum(
            sum(normalized_sizes[h]) for h in semi_hashes
        )
        content_bytes = sum(
            sum(normalized_sizes[h]) for h in content_hashes
        )
        total_bytes = skeleton_bytes + semi_bytes + content_bytes

        # Skeleton armazenado 1x (tamanho médio de cada linha skeleton)
        skeleton_stored_once = sum(
            sum(normalized_sizes[h]) / len(normalized_sizes[h])
            for h in skeleton_hashes
        )

        savings = skeleton_bytes - skeleton_stored_once
        savings_pct = (savings / total_bytes * 100) if total_bytes > 0 else 0

        # Hash do skeleton
        skeleton_content = '\n'.join(
            normalized_samples[h] for h in sorted(skeleton_hashes)
        )
        skeleton_hash = hashlib.sha256(skeleton_content.encode()).hexdigest()[:16]

        # 4. Monta relatório
        skeleton_lines = [c for c in classifications if c.category == 'skeleton']
        content_lines = [c for c in classifications if c.category == 'content']

        report = TemplateReport(
            total_articles=total_articles,
            total_lines=total_lines,
            total_unique_normalized=len(normalized_freq),
            skeleton_lines=len(skeleton_hashes),
            semi_lines=len(semi_hashes),
            content_lines=len(content_hashes),
            skeleton_bytes=skeleton_bytes,
            semi_bytes=semi_bytes,
            content_bytes=content_bytes,
            skeleton_pct=(skeleton_bytes / total_bytes * 100) if total_bytes > 0 else 0,
            skeleton_stored_once_bytes=int(skeleton_stored_once),
            potential_savings_bytes=int(savings),
            potential_savings_pct=savings_pct,
            skeleton_hash=skeleton_hash,
            top_skeleton=[asdict(c) for c in skeleton_lines[:30]],
            top_content=[asdict(c) for c in content_lines[:20]],
        )

        if verbose:
            self._print_report(report)

        return report

    def _print_report(self, r: TemplateReport):
        """Imprime relatório formatado."""
        print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🦴 RELATÓRIO DE TEMPLATE MATCHING (Normalizado){Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")

        print(f"\n{Fore.YELLOW}📊 MÉTRICAS GLOBAIS:{Style.RESET_ALL}")
        print(f"   📄 Artigos analisados       : {r.total_articles}")
        print(f"   📝 Total de linhas          : {r.total_lines}")
        print(f"   🔀 Linhas normalizadas únicas: {r.total_unique_normalized}")
        print(f"   🦴 Linhas SKELETON (≥85%)   : {Fore.GREEN}{r.skeleton_lines}{Style.RESET_ALL}")
        print(f"   🟡 Linhas SEMI (50-85%)     : {r.semi_lines}")
        print(f"   📝 Linhas CONTENT (<50%)    : {r.content_lines}")

        print(f"\n{Fore.YELLOW}💾 DISTRIBUIÇÃO DE BYTES:{Style.RESET_ALL}")
        total = r.skeleton_bytes + r.semi_bytes + r.content_bytes
        print(f"   🦴 Skeleton : {r.skeleton_bytes / 1024:>8.1f} KB ({r.skeleton_pct:.1f}%)")
        print(f"   🟡 Semi     : {r.semi_bytes / 1024:>8.1f} KB ({r.semi_bytes / total * 100:.1f}%)")
        print(f"   📝 Content  : {r.content_bytes / 1024:>8.1f} KB ({r.content_bytes / total * 100:.1f}%)")

        print(f"\n{Fore.GREEN}💰 ECONOMIA POTENCIAL:{Style.RESET_ALL}")
        print(f"   📦 Skeleton armazenado 1x   : {r.skeleton_stored_once_bytes / 1024:.1f} KB")
        print(f"   📦 Economia (skeleton 1x)   : {r.potential_savings_bytes / 1024:.1f} KB")
        print(f"   📊 Redução percentual       : {Fore.GREEN}{r.potential_savings_pct:.1f}%{Style.RESET_ALL}")
        print(f"   🔑 Skeleton hash            : {r.skeleton_hash}")

        print(f"\n{Fore.YELLOW}🔝 TOP 20 LINHAS SKELETON (normalizadas):{Style.RESET_ALL}")
        print(f"   {'Freq':>5} {'%':>5} {'AvgLen':>7}  {'Exemplo'}")
        print(f"   {'-' * 65}")
        for c in r.top_skeleton[:20]:
            print(f"   {c['frequency']:>5} {c['frequency_pct'] * 100:>4.0f}% {c['avg_original_len']:>6.0f}B  {c['sample_original'][:55]}")

        print(f"\n{Fore.YELLOW}📝 TOP 10 LINHAS CONTENT (únicas por artigo):{Style.RESET_ALL}")
        print(f"   {'Freq':>5} {'%':>5} {'AvgLen':>7}  {'Exemplo'}")
        print(f"   {'-' * 65}")
        for c in r.top_content[:10]:
            print(f"   {c['frequency']:>5} {c['frequency_pct'] * 100:>4.0f}% {c['avg_original_len']:>6.0f}B  {c['sample_original'][:55]}")

    def save_report(self, report: TemplateReport, output_path: str):
        """Salva relatório em JSON."""
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(asdict(report), f, indent=2, ensure_ascii=False)
        print(f"\n{Fore.GREEN}✅ Relatório salvo em: {output_path}{Style.RESET_ALL}")

    def extract_skeleton_template(self, html_texts: List[str], report: TemplateReport) -> str:
        """
        Extrai o template skeleton (linhas que aparecem em ≥85% dos artigos).
        Retorna o skeleton como string com {{CONTENT_SLOT}} nos lugares variáveis.
        """
        # Reconstrói as linhas normalizadas skeleton
        skeleton_hashes = set()
        for c in report.top_skeleton:
            skeleton_hashes.add(c['normalized'])

        # Usa o primeiro artigo como referência de ordem
        if not html_texts:
            return ""

        reference_lines = html_texts[0].split('\n')
        template_lines = []

        for line in reference_lines:
            stripped = line.strip()
            if not stripped:
                template_lines.append("")
                continue

            norm = normalize_line(stripped)
            norm_hash = hashlib.md5(norm.encode('utf-8')).hexdigest()[:12]

            if norm_hash in skeleton_hashes:
                # Linha skeleton: armazena a versão normalizada
                template_lines.append(norm)
            else:
                # Linha content: marca como slot variável
                template_lines.append("{{CONTENT_SLOT}}")

        return '\n'.join(template_lines)