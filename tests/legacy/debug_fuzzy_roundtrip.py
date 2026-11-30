# debug_fuzzy_roundtrip.py
# -*- coding: utf-8 -*-
"""
Debug Forense do Fuzzy Line Dictionary
Revela exatamente onde o round-trip falha e por quê.
"""
import sys
import re
import json
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).parent))

from src.houses.thoth_engine.fuzzy_line_dict import FuzzyLineDictionary
from src.houses.thoth_engine.extractor import ZIMExtractor


def diagnose():
    # Carrega dicionário
    dict_path = Path("data/fuzzy_line_dictionary.json")
    if not dict_path.exists():
        print(f"❌ Dicionário não encontrado: {dict_path}")
        return
    
    with open(dict_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    fld = FuzzyLineDictionary(min_frequency=data.get('min_frequency', 2))
    fld.pattern_encoder = data.get('pattern_encoder', {})
    fld.pattern_decoder = {int(k): v for k, v in data.get('pattern_decoder', {}).items()}
    fld.pattern_params = {int(k): v for k, v in data.get('pattern_params', {}).items()}
    
    print(f"✅ Dicionário fuzzy carregado: {len(fld.pattern_encoder)} tokens\n")
    
    # Extrai artigo do ZIM
    zim_path = Path("data/zim/wikipedia_pt_computer_maxi_2026-01.zim")
    extractor = ZIMExtractor(str(zim_path))
    
    test_html = None
    for article in extractor.yield_articles():
        html = article.get('html', '')
        if len(html) > 10000:
            test_html = html
            break
    
    if not test_html:
        print("❌ Nenhum artigo extraído")
        return
    
    print(f"📄 Artigo de teste: {len(test_html)} bytes, {len(test_html.split(chr(10)))} linhas\n")
    
    # Codifica e decodifica
    encoded, saved = fld.encode_html(test_html)
    decoded = fld.decode_html(encoded)
    
    print(f"📊 Codificação:")
    print(f"   Original:     {len(test_html):>8,} bytes")
    print(f"   Codificado:   {len(encoded):>8,} bytes")
    print(f"   Decodificado: {len(decoded):>8,} bytes")
    print(f"   Economia:     {saved:>8,} bytes ({saved/len(test_html)*100:.1f}%)\n")
    
    # === DIAGNÓSTICO 1: Round-trip global ===
    if decoded == test_html:
        print("✅ ROUND-TRIP PERFEITO!")
        return
    
    print("❌ ROUND-TRIP FALHOU. Investigando...\n")
    
    # === DIAGNÓSTICO 2: Diff linha-a-linha ===
    orig_lines = test_html.split('\n')
    dec_lines = decoded.split('\n')
    
    print(f"   Linhas originais:   {len(orig_lines)}")
    print(f"   Linhas decodificadas: {len(dec_lines)}\n")
    
    # === DIAGNÓSTICO 3: Primeiras 10 divergências com análise ===
    print(f"{'='*70}")
    print(f"🔍 PRIMEIRAS 10 DIVERGÊNCIAS (com análise de placeholders)")
    print(f"{'='*70}\n")
    
    divergences = 0
    placeholder_issues = Counter()
    
    for i, (orig, dec) in enumerate(zip(orig_lines, dec_lines)):
        if orig != dec:
            divergences += 1
            if divergences <= 10:
                print(f"LINHA {i}:")
                print(f"  ORIGINAL    : {repr(orig[:150])}")
                print(f"  DECODIFICADO: {repr(dec[:150])}")
                
                # Analisa se há placeholders não substituídos
                leftover_tokens = re.findall(r'\{PT:([0-9A-F]{5})(?::([^}]+))?\}', dec)
                if leftover_tokens:
                    print(f"  ⚠️  TOKENS NÃO DECODIFICADOS:")
                    for tid, params in leftover_tokens[:3]:
                        tid_int = int(tid, 16)
                        in_decoder = tid_int in fld.pattern_decoder
                        print(f"      Token 0x{tid}: {'✅' if in_decoder else '❌'} no decoder")
                        if params:
                            print(f"        Parâmetros: {params[:80]}...")
                
                # Analisa extração de parâmetros
                norm, values = fld.normalize_line(orig)
                if norm in fld.pattern_encoder:
                    tid = fld.pattern_encoder[norm]
                    expected_params = fld.pattern_params.get(tid, [])
                    print(f"  🔍 ANÁLISE:")
                    print(f"      Padrão normalizado: {norm[:80]}...")
                    print(f"      Parâmetros esperados: {expected_params}")
                    print(f"      Valores extraídos: {values[:5]}")
                    
                    # Verifica se há mismatch de quantidade
                    if len(values) != len(expected_params):
                        placeholder_issues['param_count_mismatch'] += 1
                        print(f"      ❌ MISMATCH: {len(values)} valores vs {len(expected_params)} esperados")
                
                print()
    
    if divergences > 10:
        print(f"   ... e mais {divergences - 10} divergências\n")
    
    # === DIAGNÓSTICO 4: Análise de problemas comuns ===
    print(f"{'='*70}")
    print(f"🔍 ANÁLISE DE PROBLEMAS COMUNS")
    print(f"{'='*70}\n")
    
    # Problema 1: Regex muito agressivo
    print(f"1️⃣  REGEX MUITO AGRESSIVO:")
    aggressive_patterns = [
        (r'<title>.*?</title>', 'Pode capturar múltiplos <title> na mesma linha'),
        (r'href="[^"]*"', 'Pode substituir href em <link> E <a> na mesma linha'),
        (r'>[^<]{1,50}<', 'Pode capturar texto entre múltiplas tags'),
    ]
    
    for pattern, issue in aggressive_patterns:
        print(f"   • {pattern}")
        print(f"     Problema: {issue}")
    
    # Problema 2: Ordem de aplicação
    print(f"\n2️⃣  ORDEM DE APLICAÇÃO:")
    print(f"   • Se aplicamos r'href=\"[^\"]*\"' ANTES de r'<title>.*?</title>'")
    print(f"     O href dentro do title pode ser substituído primeiro")
    
    # Problema 3: Placeholders duplicados
    print(f"\n3️⃣  PLACEHOLDERS DUPLICADOS:")
    print(f"   • Se linha tem: <a href=\"A\" title=\"A\">")
    print(f"     E normalizamos para: <a href=\"{{URL}}\" title=\"{{TEXT}}\">")
    print(f"     Mas extraímos apenas ['A'] (deduplicação)")
    print(f"     → Decode falha porque espera 2 valores")
    
    # === DIAGNÓSTICO 5: Sugestões de correção ===
    print(f"\n{'='*70}")
    print(f"💡 SUGESTÕES DE CORREÇÃO")
    print(f"{'='*70}\n")
    
    print(f"1. Normalizar CADA ocorrência separadamente (não deduplicar)")
    print(f"2. Usar regex mais específico (ex: r'href=\"([^\"]+)\"' com grupo)")
    print(f"3. Aplicar regex na ordem: mais específico → menos específico")
    print(f"4. No decode, substituir APENAS a primeira ocorrência de cada placeholder")
    
    print(f"\n{'='*70}")
    print(f"📊 RESUMO")
    print(f"{'='*70}\n")
    print(f"   Divergências totais: {divergences}")
    print(f"   Problemas de placeholder: {dict(placeholder_issues)}")


if __name__ == "__main__":
    diagnose()