# src/houses/thoth_engine/fuzzy_line_dict.py
# -*- coding: utf-8 -*-
"""
Fuzzy Line Dictionary v2.1 — Round-Trip Perfeito
===============================================
CORREÇÕES:
1. normalize_line usa posições exatas (não perde ordem)
2. Extração de valores em ordem de aparição (esquerda→direita)
3. decode_html substitui cada placeholder APENAS UMA VEZ (próxima ocorrência)
4. build_from_articles restaurado (estava faltando)
"""
import re
import json
from pathlib import Path
from collections import defaultdict, Counter
from typing import Dict, List, Tuple
from utils.doxcolors import Fore, Style


# Padrões com GRUPOS DE CAPTURA nomeados
# ORDEM IMPORTA: mais específico → menos específico
NORMALIZATION_PATTERNS = [
    # Atributos específicos (deve vir ANTES do genérico {{URL}})
    (r'href="([^"]*)"', 'href="{{URL}}"', 'URL'),
    (r'src="([^"]*)"', 'src="{{URL}}"', 'URL'),
    (r'action="([^"]*)"', 'action="{{URL}}"', 'URL'),

    # Atributos de texto
    (r'title="([^"]*)"', 'title="{{TEXT}}"', 'TEXT'),
    (r'alt="([^"]*)"', 'alt="{{TEXT}}"', 'TEXT'),
    (r'placeholder="([^"]*)"', 'placeholder="{{TEXT}}"', 'TEXT'),

    # IDs
    (r'\bid="([^"]*)"', 'id="{{ID}}"', 'ID'),

    # Conteúdo entre tags (texto curto)
    (r'>([^<]{1,80})<', '>{{TEXT}}<', 'TEXT'),
]


class FuzzyLineDictionary:
    """Dicionário de linhas com matching fuzzy baseado em estrutura."""

    def __init__(self, min_frequency: int = 2, max_tokens: int = 10000):
        self.min_frequency = min_frequency
        self.max_tokens = max_tokens
        self.pattern_encoder: Dict[str, int] = {}
        self.pattern_decoder: Dict[int, str] = {}
        self.pattern_params: Dict[int, List[str]] = {}
        self.stats = {
            'lines_analyzed': 0,
            'unique_patterns': 0,
            'tokens_created': 0,
            'coverage_pct': 0.0,
        }

    def normalize_line(self, line: str) -> Tuple[str, List[str]]:
        """
        Normaliza uma linha substituindo variáveis por placeholders.
        
        CORREÇÃO CRÍTICA: Usa posição exata (span) para garantir que
        extração e substituição acontecem NA MESMA ORDEM.
        
        Retorna (linha_normalizada, lista_de_valores_extraídos).
        """
        # Passo 1: Encontra TODOS os matches de todos os padrões com suas posições
        all_matches = []  # lista de (start, end, placeholder, value, pattern_name)

        for pattern, replacement, param_name in NORMALIZATION_PATTERNS:
            for match in re.finditer(pattern, line):
                start, end = match.span()
                # O valor é o primeiro grupo de captura
                if match.groups():
                    value = match.group(1)
                else:
                    value = match.group(0)
                all_matches.append((start, end, replacement, value, param_name))

        if not all_matches:
            return line, []

        # Passo 2: Ordena por posição de início (esquerda → direita)
        all_matches.sort(key=lambda x: x[0])

        # Passo 3: Remove overlaps (mantém o primeiro match em cada posição)
        filtered = []
        last_end = -1
        for match in all_matches:
            start, end, replacement, value, param_name = match
            if start >= last_end:
                filtered.append(match)
                last_end = end

        # Passo 4: Constrói a string normalizada e a lista de valores na ordem
        result_parts = []
        values = []
        cursor = 0

        for start, end, replacement, value, param_name in filtered:
            # Adiciona o texto antes deste match
            result_parts.append(line[cursor:start])
            # Adiciona o placeholder
            result_parts.append(replacement)
            # Guarda o valor NA ORDEM
            values.append(value)
            # Avança o cursor
            cursor = end

        # Adiciona o resto da string
        result_parts.append(line[cursor:])

        normalized = ''.join(result_parts)
        return normalized, values

    def build_from_articles(self, html_texts: List[str], verbose: bool = True) -> Dict:
        """
        Constrói o dicionário fuzzy a partir de uma lista de HTMLs.
        Estratégia: normaliza linhas, agrupa por padrão, cria tokens para padrões frequentes.
        """
        if verbose:
            print(f"\n{Fore.CYAN}🧬 [FUZZY LINE DICT] Construindo dicionário fuzzy...{Style.RESET_ALL}")
            print(f"   📊 Artigos: {len(html_texts)}")
            print(f"   🎯 Frequência mínima: {self.min_frequency}")
            print(f"   🔢 Máximo de tokens: {self.max_tokens}")

        # 1. Normaliza todas as linhas e conta frequências
        pattern_counter = Counter()
        pattern_examples = defaultdict(list)
        total_lines = 0

        for html in html_texts:
            lines = html.split('\n')
            total_lines += len(lines)

            seen_in_article = set()
            for line in lines:
                if not line.strip():
                    continue

                normalized, _ = self.normalize_line(line)

                if normalized not in seen_in_article:
                    pattern_counter[normalized] += 1
                    seen_in_article.add(normalized)

                if len(pattern_examples[normalized]) < 3:
                    pattern_examples[normalized].append(line)

        self.stats['lines_analyzed'] = total_lines
        self.stats['unique_patterns'] = len(pattern_counter)

        if verbose:
            print(f"   📝 Linhas totais: {total_lines:,}")
            print(f"   🔀 Padrões únicos: {len(pattern_counter):,}")

        # 2. Filtra padrões frequentes
        frequent_patterns = [
            (pattern, count)
            for pattern, count in pattern_counter.items()
            if count >= self.min_frequency
        ]
        frequent_patterns.sort(key=lambda x: x[1], reverse=True)

        if verbose:
            print(f"   ✅ Padrões frequentes (≥{self.min_frequency}x): {len(frequent_patterns)}")

        # 3. Cria tokens
        self.pattern_encoder = {}
        self.pattern_decoder = {}
        self.pattern_params = {}

        for i, (pattern, count) in enumerate(frequent_patterns[:self.max_tokens]):
            token_id = 0x20000 + i
            self.pattern_encoder[pattern] = token_id
            self.pattern_decoder[token_id] = pattern

            # Extrai nomes de parâmetros NA ORDEM em que aparecem
            params = re.findall(r'\{\{(\w+)\}\}', pattern)
            self.pattern_params[token_id] = params

        self.stats['tokens_created'] = len(self.pattern_encoder)

        # 4. Calcula cobertura
        tokenized_lines = sum(count for _, count in frequent_patterns[:self.max_tokens])
        self.stats['coverage_pct'] = (tokenized_lines / total_lines * 100) if total_lines > 0 else 0

        if verbose:
            print(f"   🔢 Tokens criados: {len(self.pattern_encoder):,}")
            print(f"   📊 Cobertura: {self.stats['coverage_pct']:.1f}% das linhas")

            print(f"\n{Fore.YELLOW}🔝 TOP 10 PADRÕES MAIS FREQUENTES:{Style.RESET_ALL}")
            print(f"   {'Token':<10} {'Freq':>8} {'%':>6}  {'Padrão (truncado)'}")
            print(f"   {'-'*80}")
            for i, (pattern, count) in enumerate(frequent_patterns[:10]):
                token_id = 0x20000 + i
                pct = count / len(html_texts) * 100
                truncated = pattern[:60].replace('\n', ' ')
                print(f"   0x{token_id:05X}   {count:>8} {pct:>5.1f}%  {truncated}...")

        return self.stats

    def encode_html(self, html: str) -> Tuple[str, int]:
        """Codifica um HTML usando o dicionário fuzzy."""
        lines = html.split('\n')
        encoded_lines = []
        bytes_saved = 0

        for line in lines:
            if not line.strip():
                encoded_lines.append(line)
                continue

            normalized, values = self.normalize_line(line)

            if normalized in self.pattern_encoder:
                token_id = self.pattern_encoder[normalized]

                # Cria placeholder com parâmetros
                if values:
                    params_str = '|'.join(values)
                    placeholder = f"{{PT:{token_id:05X}:{params_str}}}"
                else:
                    placeholder = f"{{PT:{token_id:05X}}}"

                line_size = len(line.encode('utf-8'))
                placeholder_size = len(placeholder.encode('utf-8'))

                if line_size > placeholder_size + 2:
                    encoded_lines.append(placeholder)
                    bytes_saved += line_size - placeholder_size
                else:
                    encoded_lines.append(line)
            else:
                encoded_lines.append(line)

        return '\n'.join(encoded_lines), bytes_saved

    def decode_html(self, encoded_html: str) -> str:
        """
        Decodifica um HTML usando o dicionário fuzzy.
        
        CORREÇÃO CRÍTICA: substitui cada placeholder APENAS UMA VEZ,
        na ordem em que aparecem na lista de parâmetros.
        """
        def replace_token(match):
            full_match = match.group(0)
            token_id = int(match.group(1), 16)
            params_str = match.group(2)

            if token_id not in self.pattern_decoder:
                return full_match

            pattern = self.pattern_decoder[token_id]

            if not params_str:
                return pattern

            values = params_str.split('|')

            # CORREÇÃO: substitui cada {{PLACEHOLDER}} pela PRÓXIMA ocorrência
            result = pattern
            value_idx = 0

            # Itera sobre cada placeholder no padrão, na ordem
            for placeholder_match in re.finditer(r'\{\{(\w+)\}\}', pattern):
                placeholder_name = placeholder_match.group(0)  # ex: "{{URL}}"
                if value_idx < len(values):
                    # Substitui apenas ESTA ocorrência específica
                    result = result.replace(placeholder_name, values[value_idx], 1)
                    value_idx += 1

            return result

        return re.sub(r'\{PT:([0-9A-F]{5})(?::([^}]+))?\}', replace_token, encoded_html)

    def save(self, output_path: str):
        """Salva o dicionário em JSON."""
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)

        data = {
            'version': '2.1',
            'strategy': 'fuzzy_line_matching_v2',
            'min_frequency': self.min_frequency,
            'max_tokens': self.max_tokens,
            'stats': self.stats,
            'pattern_encoder': self.pattern_encoder,
            'pattern_decoder': {str(k): v for k, v in self.pattern_decoder.items()},
            'pattern_params': {str(k): v for k, v in self.pattern_params.items()},
        }

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        print(f"\n{Fore.GREEN}✅ Dicionário fuzzy salvo em: {output_path}{Style.RESET_ALL}")
        print(f"   📦 Tamanho: {Path(output_path).stat().st_size / 1024:.1f} KB")

    def load(self, input_path: str):
        """Carrega o dicionário de JSON."""
        with open(input_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        self.min_frequency = data.get('min_frequency', 2)
        self.max_tokens = data.get('max_tokens', 10000)
        self.stats = data.get('stats', {})
        self.pattern_encoder = data.get('pattern_encoder', {})
        self.pattern_decoder = {int(k): v for k, v in data.get('pattern_decoder', {}).items()}
        self.pattern_params = {int(k): v for k, v in data.get('pattern_params', {}).items()}

        print(f"{Fore.GREEN}✅ Dicionário fuzzy carregado de: {input_path}{Style.RESET_ALL}")
        print(f"   🔢 Tokens: {len(self.pattern_encoder):,}")
        print(f"   📊 Cobertura: {self.stats.get('coverage_pct', 0):.1f}%")