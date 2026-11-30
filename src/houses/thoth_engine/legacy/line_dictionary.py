# src/houses/thoth_engine/line_dictionary.py
# -*- coding: utf-8 -*-
"""
Line Dictionary v2 — Dicionário de Linhas HTML (Estratégia: 2+ artigos).
Estratégia: Se uma linha aparece idêntica em 2+ artigos, vira token.
Preserva indentação completa para round-trip perfeito.
"""
import json
import re
from pathlib import Path
from collections import Counter
from typing import Dict, List, Tuple, Optional
from utils.doxcolors import Fore, Style


class LineDictionary:
    """Dicionário de linhas HTML baseado em ocorrência em 2+ artigos."""

    def __init__(self, min_articles: int = 2, max_tokens: int = 65536):
        self.min_articles = min_articles
        self.max_tokens = max_tokens
        self.encoder: Dict[str, int] = {}  # linha_completa → token_id
        self.decoder: Dict[int, str] = {}  # token_id → linha_completa
        self.stats = {
            'lines_analyzed': 0,
            'unique_lines': 0,
            'tokens_created': 0,
            'coverage_pct': 0.0,
        }

    def build_from_articles(self, html_texts: List[str], verbose: bool = True) -> Dict:
        """
        Constrói o dicionário a partir de uma lista de HTMLs.
        Estratégia: linha que aparece em >= min_articles artigos vira token.
        """
        if verbose:
            print(f"\n{Fore.CYAN}🧬 [LINE DICT v2] Construindo dicionário de linhas...{Style.RESET_ALL}")
            print(f"   📊 Artigos: {len(html_texts)}")
            print(f"   🎯 Mínimo de artigos: {self.min_articles}")
            print(f"   🔢 Máximo de tokens: {self.max_tokens}")

        # 1. Conta em quantos artigos cada linha aparece
        line_article_count = Counter()  # linha → número de artigos distintos
        line_total_count = Counter()    # linha → total de ocorrências
        total_lines = 0

        for html in html_texts:
            lines = html.split('\n')
            total_lines += len(lines)
            
            seen_in_this_article = set()
            for line in lines:
                # Usa a linha COMPLETA (com indentação) para preservar round-trip
                if line and line not in seen_in_this_article:
                    line_article_count[line] += 1
                    seen_in_this_article.add(line)
                line_total_count[line] += 1

        self.stats['lines_analyzed'] = total_lines
        self.stats['unique_lines'] = len(line_article_count)

        if verbose:
            print(f"   📝 Linhas totais: {total_lines:,}")
            print(f"   🔀 Linhas únicas: {len(line_article_count):,}")

        # 2. Filtra linhas que aparecem em >= min_articles artigos
        frequent_lines = [
            (line, article_count, line_total_count[line])
            for line, article_count in line_article_count.items()
            if article_count >= self.min_articles
        ]

        # Ordena por frequência total (mais frequente primeiro)
        frequent_lines.sort(key=lambda x: x[2], reverse=True)

        if verbose:
            print(f"   ✅ Linhas em ≥{self.min_articles} artigos: {len(frequent_lines)}")

        # 3. Cria tokens (limita a max_tokens)
        self.encoder = {}
        self.decoder = {}

        for i, (line, article_count, total_count) in enumerate(frequent_lines[:self.max_tokens]):
            token_id = 0x10000 + i  # Tokens começam em 65536 para evitar colisão com ASCII
            self.encoder[line] = token_id
            self.decoder[token_id] = line

        self.stats['tokens_created'] = len(self.encoder)

        # 4. Calcula cobertura (% de linhas que serão tokenizadas)
        tokenized_lines = sum(total_count for _, _, total_count in frequent_lines[:self.max_tokens])
        self.stats['coverage_pct'] = (tokenized_lines / total_lines * 100) if total_lines > 0 else 0

        if verbose:
            print(f"   🔢 Tokens criados: {len(self.encoder):,}")
            print(f"   📊 Cobertura: {self.stats['coverage_pct']:.1f}% das linhas")

            # Top 10 linhas mais frequentes
            print(f"\n{Fore.YELLOW}🔝 TOP 10 LINHAS MAIS FREQUENTES:{Style.RESET_ALL}")
            print(f"   {'Token':<10} {'Artigos':>8} {'Total':>8} {'%':>6}  {'Linha (truncada)'}")
            print(f"   {'-'*80}")
            for i, (line, article_count, total_count) in enumerate(frequent_lines[:10]):
                token_id = 0x10000 + i
                pct = article_count / len(html_texts) * 100
                truncated = line[:60].replace('\n', ' ')
                print(f"   0x{token_id:04X}     {article_count:>8} {total_count:>8} {pct:>5.1f}%  {truncated}...")

        return self.stats

    def encode_html(self, html: str) -> Tuple[str, int]:
        """Codifica um HTML usando o dicionário (com filtro de custo-benefício)."""
        lines = html.split('\n')
        encoded_lines = []
        bytes_saved = 0

        for line in lines:
            if line in self.encoder:
                token_id = self.encoder[line]
                placeholder = f"{{TOKEN:{token_id:05X}}}"  # 🔥 5 dígitos
                
                # Filtro de custo-benefício: só tokeniza se vale a pena
                line_size = len(line.encode('utf-8'))
                placeholder_size = len(placeholder.encode('utf-8'))
                
                if line_size > placeholder_size + 2:  # Pelo menos 2 bytes de ganho
                    encoded_lines.append(placeholder)
                    bytes_saved += line_size - placeholder_size
                else:
                    encoded_lines.append(line)  # Mantém linha original
            else:
                encoded_lines.append(line)

        return '\n'.join(encoded_lines), bytes_saved

    def decode_html(self, encoded_html: str) -> str:
        """Decodifica um HTML usando o dicionário (round-trip perfeito)."""
        def replace_token(match):
            token_id = int(match.group(1), 16)
            return self.decoder.get(token_id, match.group(0))

        # 🔥 Regex aceita 4 OU 5 dígitos hex (flexível)
        return re.sub(r'\{TOKEN:([0-9A-F]{4,5})\}', replace_token, encoded_html)

    def save(self, output_path: str):
        """Salva o dicionário em JSON."""
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)

        data = {
            'version': '2.0',
            'strategy': 'line_frequency_2plus',
            'min_articles': self.min_articles,
            'max_tokens': self.max_tokens,
            'stats': self.stats,
            'encoder': self.encoder,
            'decoder': {str(k): v for k, v in self.decoder.items()},
        }

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        print(f"\n{Fore.GREEN}✅ Dicionário salvo em: {output_path}{Style.RESET_ALL}")
        print(f"   📦 Tamanho: {Path(output_path).stat().st_size / 1024:.1f} KB")

    def load(self, input_path: str):
        """Carrega o dicionário de JSON."""
        with open(input_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        self.min_articles = data.get('min_articles', 2)
        self.max_tokens = data.get('max_tokens', 65536)
        self.stats = data.get('stats', {})
        self.encoder = data.get('encoder', {})
        self.decoder = {int(k): v for k, v in data.get('decoder', {}).items()}

        print(f"{Fore.GREEN}✅ Dicionário carregado de: {input_path}{Style.RESET_ALL}")
        print(f"   🔢 Tokens: {len(self.encoder):,}")
        print(f"   📊 Cobertura: {self.stats.get('coverage_pct', 0):.1f}%")