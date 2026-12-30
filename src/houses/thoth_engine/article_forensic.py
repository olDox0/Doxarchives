# src/houses/thoth_engine/article_forensic.py
# -*- coding: utf-8 -*-
"""
Article Forensic — Dissecção Cirúrgica de Artigo Representativo.
Pega o maior artigo do ZIM e aplica limpeza progressiva,
medindo o impacto de cada etapa de remoção.
"""
import re
import os
import json
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Tuple, Optional
from utils.doxcolors import Fore, Style


@dataclass
class CleaningStage:
    """Uma etapa de limpeza com métricas."""
    name: str
    description: str
    pattern: str  # regex para remover
    bytes_before: int = 0
    bytes_after: int = 0
    bytes_removed: int = 0
    occurrences: int = 0
    removed_samples: List[str] = field(default_factory=list)
    safe_to_remove: bool = True  # True se não afeta legibilidade
    risk_level: str = "low"  # low/medium/high


class ArticleForensic:
    """Dissecção cirúrgica de artigo representativo."""

    # Etapas de limpeza progressiva (ordem importa)
    CLEANING_STAGES = [
        CleaningStage(
            name="COMMENTS",
            description="Comentários HTML (<!-- ... -->)",
            pattern=r'<!--.*?-->',
            safe_to_remove=True,
            risk_level="none"
        ),
        CleaningStage(
            name="JS_INLINE",
            description="JavaScript inline (<script>...</script>)",
            pattern=r'<script[^>]*>.*?</script>',
            safe_to_remove=True,
            risk_level="low"
        ),
        CleaningStage(
            name="JS_EXTERNAL",
            description="JavaScript externo (<script src=...>)",
            pattern=r'<script\s+src=[^>]*></script>',
            safe_to_remove=True,
            risk_level="low"
        ),
        CleaningStage(
            name="CSS_INLINE",
            description="CSS inline (<style>...</style>)",
            pattern=r'<style[^>]*>.*?</style>',
            safe_to_remove=False,  # Pode afetar renderização
            risk_level="medium"
        ),
        CleaningStage(
            name="TRACKING_PIXELS",
            description="Pixels de rastreamento (1x1, noscript)",
            pattern=r'<noscript>.*?</noscript>|<img[^>]*width="1"[^>]*height="1"[^>]*/>',
            safe_to_remove=True,
            risk_level="none"
        ),
        CleaningStage(
            name="META_SOCIAL",
            description="Meta tags Open Graph / Twitter",
            pattern=r'<meta\s+property="og:[^"]*"[^>]*/?>|<meta\s+name="twitter:[^"]*"[^>]*/?>',
            safe_to_remove=True,
            risk_level="none"
        ),
        CleaningStage(
            name="META_TECHNICAL",
            description="Meta tags técnicas (generator, referrer, etc)",
            pattern=r'<meta\s+name="(generator|referrer|format-detection|robots|ResourceLoaderDynamicStyles)"[^>]*/?>',
            safe_to_remove=True,
            risk_level="none"
        ),
        CleaningStage(
            name="LINK_PREFETCH",
            description="Links de prefetch/preconnect/dns-prefetch",
            pattern=r'<link\s+rel="(dns-prefetch|preconnect|prefetch)"[^>]*/?>',
            safe_to_remove=True,
            risk_level="none"
        ),
        CleaningStage(
            name="JSON_LD",
            description="Schema.org JSON-LD (SEO metadata)",
            pattern=r'<script\s+type="application/ld\+json">.*?</script>',
            safe_to_remove=True,
            risk_level="none"
        ),
        CleaningStage(
            name="HIDDEN_CATEGORIES",
            description="Categorias ocultas da Wikipedia",
            pattern=r'<div\s+id="mw-hidden-catlinks"[^>]*>.*?</div>\s*</div>',
            safe_to_remove=True,
            risk_level="none"
        ),
        CleaningStage(
            name="EDIT_LINKS",
            description="Links de edição (action=edit)",
            pattern=r'<a[^>]*action=edit[^>]*>.*?</a>',
            safe_to_remove=True,
            risk_level="none"
        ),
        CleaningStage(
            name="PRINT_FOOTER",
            description="Footer de impressão (printfooter)",
            pattern=r'<div\s+class="printfooter"[^>]*>.*?</div>',
            safe_to_remove=True,
            risk_level="none"
        ),
        CleaningStage(
            name="EMPTY_DIVS",
            description="Divs vazias (sem conteúdo)",
            pattern=r'<div[^>]*>\s*</div>',
            safe_to_remove=True,
            risk_level="none"
        ),
        CleaningStage(
            name="WHITESPACE_EXCESS",
            description="Espaços em branco excessivos",
            pattern=r'\n\s*\n\s*\n',
            safe_to_remove=True,
            risk_level="none"
        ),
    ]

    def __init__(self, zim_path: str):
        self.zim_path = Path(zim_path)

    def find_largest_article(self, extractor, sample_size: int = 500) -> Tuple[dict, int]:
        """Encontra o maior artigo do ZIM (mais representativo)."""
        largest = None
        largest_size = 0
        checked = 0

        for article in extractor.yield_articles():
            html = article.get('html', '')
            size = len(html.encode('utf-8'))

            if size > largest_size:
                largest = article
                largest_size = size

            checked += 1
            if checked >= sample_size:
                break

        return largest, checked

    def dissect(self, html: str, article_id: int = 0, title: str = "") -> Dict:
        """
        Dissecção progressiva do HTML.
        Aplica cada etapa de limpeza e mede o impacto.
        """
        results = {
            'article_id': article_id,
            'title': title,
            'original_size': len(html.encode('utf-8')),
            'original_html': html,  # 🔥 NOVO: guarda o original
            'stages': [],
            'cumulative_html': html,
            'total_removed': 0,
            'final_size': 0,
        }

        current_html = html

        for stage in self.CLEANING_STAGES:
            stage_before = len(current_html.encode('utf-8'))

            # Encontra todas as ocorrências
            matches = re.findall(stage.pattern, current_html, re.DOTALL | re.IGNORECASE)
            occurrences = len(matches)

            # Guarda amostras (primeiras 3)
            samples = []
            for m in matches[:3]:
                sample = m[:120].replace('\n', ' ').strip()
                if sample:
                    samples.append(sample)

            # Remove
            new_html = re.sub(stage.pattern, '', current_html, flags=re.DOTALL | re.IGNORECASE)
            stage_after = len(new_html.encode('utf-8'))
            removed = stage_before - stage_after

            # Atualiza stage
            stage.bytes_before = stage_before
            stage.bytes_after = stage_after
            stage.bytes_removed = removed
            stage.occurrences = occurrences
            stage.removed_samples = samples

            results['stages'].append({
                'name': stage.name,
                'description': stage.description,
                'bytes_before': stage_before,
                'bytes_after': stage_after,
                'bytes_removed': removed,
                'occurrences': occurrences,
                'safe_to_remove': stage.safe_to_remove,
                'risk_level': stage.risk_level,
                'samples': samples,
            })

            results['total_removed'] += removed
            current_html = new_html

        results['final_size'] = len(current_html.encode('utf-8'))
        results['cumulative_html'] = current_html
        results['reduction_pct'] = (
            (results['original_size'] - results['final_size']) / results['original_size'] * 100
            if results['original_size'] > 0 else 0
        )

        return results

    def print_report(self, results: Dict, save_dir: Optional[str] = None, original_html: str = None):
#    def print_report(self, results: Dict, save_dir: Optional[str] = None):
        """Imprime relatório forense detalhado."""
        print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}🔬 ARTICLE FORENSIC — Dissecção Cirúrgica{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")

        print(f"\n{Fore.YELLOW}📄 ARTIGO ANALISADO:{Style.RESET_ALL}")
        print(f"   ID: {results['article_id']}")
        print(f"   Título: {results['title'][:60]}")
        print(f"   Tamanho original: {results['original_size'] / 1024:.1f} KB")

        print(f"\n{Fore.YELLOW}🧹 LIMPEZA PROGRESSIVA:{Style.RESET_ALL}")
        print(f"   {'Etapa':<20} {'Removido':>10} {'Ocorrências':>12} {'Risco':>8} {'Seguro?'}")
        print(f"   {'─' * 65}")

        cumulative_removed = 0
        for stage in results['stages']:
            if stage['bytes_removed'] == 0 and stage['occurrences'] == 0:
                continue

            cumulative_removed += stage['bytes_removed']

            risk_color = {
                'none': Fore.GREEN,
                'low': Fore.GREEN,
                'medium': Fore.YELLOW,
                'high': Fore.RED,
            }.get(stage['risk_level'], Fore.WHITE)

            safe_icon = "✅" if stage['safe_to_remove'] else "⚠️"

            print(f"   {stage['name']:<20} "
                  f"{stage['bytes_removed']/1024:>8.1f}KB "
                  f"{stage['occurrences']:>12} "
                  f"{risk_color}{stage['risk_level']:>8}{Style.RESET_ALL} "
                  f"{safe_icon}")

        print(f"   {'─' * 65}")
        print(f"   {'TOTAL REMOVIDO':<20} {cumulative_removed/1024:>8.1f}KB")

        # Detalhes das etapas com remoção significativa
        significant = [s for s in results['stages'] if s['bytes_removed'] > 100]
        if significant:
            print(f"\n{Fore.YELLOW}🔍 DETALHES DAS REMOÇÕES SIGNIFICATIVAS:{Style.RESET_ALL}")
            for stage in significant:
                print(f"\n   {Fore.CYAN}▸ {stage['name']}{Style.RESET_ALL}: {stage['description']}")
                print(f"     Removido: {stage['bytes_removed']/1024:.1f}KB ({stage['occurrences']} ocorrências)")
                if stage['samples']:
                    print(f"     Amostras:")
                    for i, sample in enumerate(stage['samples'][:2], 1):
                        print(f"       {i}. {sample[:80]}...")

        # Resumo final
        print(f"\n{Fore.GREEN}{'═' * 70}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}📊 RESULTADO FINAL:{Style.RESET_ALL}")
        print(f"{Fore.GREEN}{'═' * 70}{Style.RESET_ALL}")
        print(f"   Original     : {results['original_size']/1024:>8.1f} KB")
        print(f"   Após limpeza : {results['final_size']/1024:>8.1f} KB")
        print(f"   Removido     : {cumulative_removed/1024:>8.1f} KB")
        print(f"   {Fore.GREEN}{Style.BRIGHT}Redução      : {results['reduction_pct']:>7.1f}%{Style.RESET_ALL}")

        # Classificação do que é seguro remover
        safe_removals = [s for s in results['stages']
                        if s['safe_to_remove'] and s['bytes_removed'] > 0]
        unsafe_removals = [s for s in results['stages']
                          if not s['safe_to_remove'] and s['bytes_removed'] > 0]

        safe_total = sum(s['bytes_removed'] for s in safe_removals)
        unsafe_total = sum(s['bytes_removed'] for s in unsafe_removals)

        print(f"\n{Fore.YELLOW}🎯 CLASSIFICAÇÃO DE SEGURANÇA:{Style.RESET_ALL}")
        print(f"   {Fore.GREEN}✅ Seguro remover  : {safe_total/1024:.1f} KB ({len(safe_removals)} categorias){Style.RESET_ALL}")
        print(f"   {Fore.YELLOW}⚠️  Requer avaliação: {unsafe_total/1024:.1f} KB ({len(unsafe_removals)} categorias){Style.RESET_ALL}")

        # Salva artefatos se solicitado
        if save_dir:
            self._save_artifacts(results, save_dir, original_html=original_html)
        
    def _save_artifacts(self, results: Dict, save_dir: str, original_html: str = None):
        """Salva artefatos forenses em disco."""
        out_dir = Path(save_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        # 🔥 NOVO: Salva HTML original (antes de qualquer limpeza)
        if original_html:
            original_path = out_dir / f"article_{results['article_id']}_original.html"
            original_path.write_text(original_html, encoding='utf-8')

        # HTML após limpeza
        cleaned_path = out_dir / f"article_{results['article_id']}_cleaned.html"
        cleaned_path.write_text(results['cumulative_html'], encoding='utf-8')

        # Relatório JSON
        report_path = out_dir / f"article_{results['article_id']}_forensic.json"
        with open(report_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2, ensure_ascii=False, default=str)

        # Arquivo de "lixo"
        trash_path = out_dir / f"article_{results['article_id']}_trash.txt"
        with open(trash_path, 'w', encoding='utf-8') as f:
            f.write(f"# LIXO REMOVIDO DO ARTIGO {results['article_id']}\n")
            f.write(f"# Título: {results['title']}\n")
            f.write(f"# Total removido: {sum(s['bytes_removed'] for s in results['stages'])/1024:.1f} KB\n\n")

            for stage in results['stages']:
                if stage['bytes_removed'] > 0:
                    f.write(f"\n{'='*60}\n")
                    f.write(f"## {stage['name']}: {stage['description']}\n")
                    f.write(f"## Removido: {stage['bytes_removed']/1024:.1f} KB ({stage['occurrences']}x)\n")
                    f.write(f"## Seguro: {'SIM' if stage['safe_to_remove'] else 'NÃO'}\n")
                    f.write(f"{'='*60}\n\n")
                    for i, sample in enumerate(stage['samples'], 1):
                        f.write(f"Amostra {i}:\n{sample}\n\n")

        print(f"\n{Fore.GREEN}💾 Artefatos salvos em: {out_dir}{Style.RESET_ALL}")
        if original_html:
            print(f"   ├─ {original_path.name}  ← 🔥 NOVO")
        print(f"   ├─ {cleaned_path.name}")
        print(f"   ├─ {report_path.name}")
        print(f"   └─ {trash_path.name}")
