# src/houses/thoth_engine/forensic_brief.py
# -*- coding: utf-8 -*-
"""
Forensic Brief — Resumo Compacto para Análise por LLM.
Gera relatório breve (máx ~80 linhas) sem HTML completo.
Ideal para copiar e colar no chat para avaliação estratégica.
"""
import json
from pathlib import Path
from typing import Optional
from utils.doxcolors import Fore, Style


class ForensicBrief:
    """Gera resumos compactos de artigos forenses."""

    def __init__(self, forensic_dir: str = "data/forensic"):
        self.dir = Path(forensic_dir)

    def list_articles(self) -> list:
        """Lista artigos disponíveis."""
        articles = set()
        for f in self.dir.glob("article_*_forensic.json"):
            parts = f.stem.split('_')
            if len(parts) >= 2:
                articles.add(parts[1])
        return sorted(articles, key=lambda x: int(x) if x.isdigit() else 0)

    def generate_brief(self, article_id: str) -> Optional[str]:
        """Gera resumo compacto do artigo forense."""
        json_path = self.dir / f"article_{article_id}_forensic.json"

        if not json_path.exists():
            return None

        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            return None

        # Monta o brief
        lines = []
        lines.append(f"🔬 FORENSIC BRIEF — Article {article_id}")
        lines.append("=" * 70)

        # Metadados
        lines.append(f"\n📄 METADADOS:")
        lines.append(f"   ID: {data.get('article_id', 'N/A')}")
        lines.append(f"   Título: {data.get('title', 'N/A')[:60]}")
        lines.append(f"   Tamanho original: {data.get('original_size', 0) / 1024:.1f} KB")
        lines.append(f"   Tamanho final: {data.get('final_size', 0) / 1024:.1f} KB")
        lines.append(f"   Redução: {data.get('reduction_pct', 0):.1f}%")

        # Tabela de remoções
        lines.append(f"\n🧹 REMOÇÕES POR CATEGORIA:")
        lines.append(f"   {'Categoria':<20} {'KB':>8} {'Qtd':>6} {'Risco':<8} {'Seguro?'}")
        lines.append(f"   {'-' * 55}")

        stages = data.get('stages', [])
        for stage in stages:
            if stage.get('bytes_removed', 0) > 0 or stage.get('occurrences', 0) > 0:
                safe = "✅" if stage.get('safe_to_remove') else "⚠️"
                lines.append(
                    f"   {stage['name']:<20} "
                    f"{stage['bytes_removed']/1024:>7.1f} "
                    f"{stage['occurrences']:>6} "
                    f"{stage['risk_level']:<8} "
                    f"{safe}"
                )

        # Amostras de categorias significativas (>100 bytes removidos)
        significant = [s for s in stages if s.get('bytes_removed', 0) > 100]
        if significant:
            lines.append(f"\n🔍 AMOSTRAS DAS CATEGORIAS SIGNIFICATIVAS:")

            for stage in significant:
                lines.append(f"\n   ▸ {stage['name']}: {stage['description']}")
                lines.append(f"     Removido: {stage['bytes_removed']/1024:.1f} KB ({stage['occurrences']}x)")

                samples = stage.get('samples', [])
                if samples:
                    lines.append(f"     Amostras (truncadas a 150 chars):")
                    for i, sample in enumerate(samples[:3], 1):
                        truncated = sample[:150].replace('\n', ' ').replace('\r', '')
                        lines.append(f"       {i}. {truncated}...")

        # Classificação de segurança
        safe_removals = [s for s in stages if s.get('safe_to_remove') and s.get('bytes_removed', 0) > 0]
        unsafe_removals = [s for s in stages if not s.get('safe_to_remove') and s.get('bytes_removed', 0) > 0]

        safe_total = sum(s.get('bytes_removed', 0) for s in safe_removals)
        unsafe_total = sum(s.get('bytes_removed', 0) for s in unsafe_removals)

        lines.append(f"\n🎯 CLASSIFICAÇÃO DE SEGURANÇA:")
        lines.append(f"   ✅ Seguro remover  : {safe_total/1024:.1f} KB ({len(safe_removals)} categorias)")
        lines.append(f"   ⚠️  Requer avaliação: {unsafe_total/1024:.1f} KB ({len(unsafe_removals)} categorias)")

        # Recomendações automáticas
        lines.append(f"\n💡 RECOMENDAÇÕES:")

        css_stage = next((s for s in stages if s['name'] == 'CSS_INLINE'), None)
        if css_stage and css_stage.get('bytes_removed', 0) > 1000:
            lines.append(f"   🔸 CSS Inline ({css_stage['bytes_removed']/1024:.1f} KB):")
            lines.append(f"      → Extrair para arquivo CSS separado (1x por ZIM)")
            lines.append(f"      → Manter apenas referência ao CSS externo")

        js_stage = next((s for s in stages if s['name'] in ['JS_INLINE', 'JS_EXTERNAL']), None)
        if js_stage and js_stage.get('bytes_removed', 0) > 100:
            lines.append(f"   🔸 JavaScript ({js_stage['bytes_removed']/1024:.1f} KB):")
            lines.append(f"      → Remover completamente (não necessário para leitura offline)")

        empty_stage = next((s for s in stages if s['name'] == 'EMPTY_DIVS'), None)
        if empty_stage and empty_stage.get('bytes_removed', 0) > 100:
            lines.append(f"   🔸 Divs vazias ({empty_stage['bytes_removed']/1024:.1f} KB):")
            lines.append(f"      → Remover (zero valor semântico)")

        lines.append(f"\n{'=' * 70}")
        lines.append(f"Fim do brief. Total: {len(lines)} linhas.")

        return '\n'.join(lines)

    def print_brief(self, article_id: str):
        """Imprime o brief no terminal."""
        brief = self.generate_brief(article_id)
        if brief:
            print(f"\n{Fore.CYAN}{brief}{Style.RESET_ALL}\n")
        else:
            print(f"{Fore.RED}❌ Artigo {article_id} não encontrado em {self.dir}{Style.RESET_ALL}")
