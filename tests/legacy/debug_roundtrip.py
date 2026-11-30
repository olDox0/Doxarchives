# debug_roundtrip.py
# -*- coding: utf-8 -*-
"""
Diagnóstico forense do round-trip do line_dictionary.
Mostra EXATAMENTE onde a decodificação diverge do original.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.houses.thoth_engine.line_dictionary import LineDictionary
from src.houses.thoth_engine.extractor import ZIMExtractor


def diagnose():
    # Carrega o dicionário
    dict_path = Path("data/line_dictionary.json")
    ld = LineDictionary(min_articles=2, max_tokens=65536)
    ld.load(str(dict_path))
    
    print(f"✅ Dicionário carregado: {len(ld.encoder)} tokens\n")
    
    # Extrai um artigo do ZIM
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
    encoded, saved = ld.encode_html(test_html)
    decoded = ld.decode_html(encoded)
    
    print(f"📊 Codificação:")
    print(f"   Original:   {len(test_html):>8,} bytes")
    print(f"   Codificado: {len(encoded):>8,} bytes")
    print(f"   Decodificado: {len(decoded):>8,} bytes")
    print(f"   Economia:   {saved:>8,} bytes ({saved/len(test_html)*100:.1f}%)\n")
    
    # === DIAGNÓSTICO 1: Round-trip global ===
    if decoded == test_html:
        print("✅ ROUND-TRIP PERFEITO! (bug resolvido)")
        return
    
    print("❌ ROUND-TRIP FALHOU. Investigando...\n")
    
    # === DIAGNÓSTICO 2: Diff linha-a-linha ===
    orig_lines = test_html.split('\n')
    dec_lines = decoded.split('\n')
    
    print(f"   Linhas originais:   {len(orig_lines)}")
    print(f"   Linhas decodificadas: {len(dec_lines)}")
    
    if len(orig_lines) != len(dec_lines):
        print(f"   ⚠️  DIFERENÇA NO NÚMERO DE LINHAS!")
        print(f"       Isso indica que o placeholder {{TOKEN:XXXX}} contém \\n ou quebra a estrutura\n")
    
    # === DIAGNÓSTICO 3: Mostra as primeiras divergências ===
    print(f"\n{'='*70}")
    print(f"🔍 PRIMEIRAS 10 DIVERGÊNCIAS LINHA-A-LINHA:")
    print(f"{'='*70}\n")
    
    divergences = 0
    for i, (orig, dec) in enumerate(zip(orig_lines, dec_lines)):
        if orig != dec:
            divergences += 1
            if divergences <= 10:
                print(f"LINHA {i}:")
                print(f"  ORIGINAL    : {repr(orig[:120])}")
                print(f"  DECODIFICADO: {repr(dec[:120])}")
                print()
    
    if divergences > 10:
        print(f"   ... e mais {divergences - 10} divergências\n")
    
    # === DIAGNÓSTICO 4: Verifica colisão com placeholder ===
    print(f"\n{'='*70}")
    print(f"🔍 VERIFICAÇÃO DE COLISÃO COM PLACEHOLDER:")
    print(f"{'='*70}\n")
    
    if '{TOKEN:' in test_html:
        print(f"   ⚠️  O HTML ORIGINAL CONTÉM '{{TOKEN:' LITERALMENTE!")
        # Encontra onde
        for i, line in enumerate(orig_lines):
            if '{TOKEN:' in line:
                print(f"      Linha {i}: {repr(line[:100])}")
    else:
        print(f"   ✅ Nenhuma colisão com '{{TOKEN:' detectada")
    
    # === DIAGNÓSTICO 5: Verifica tokens que o encoder NÃO pegou ===
    print(f"\n{'='*70}")
    print(f"🔍 TOKENS NO ENCODED QUE NÃO FORAM DECODIFICADOS:")
    print(f"{'='*70}\n")
    
    import re
    leftover_tokens = re.findall(r'\{TOKEN:([0-9A-F]{4})\}', decoded)
    if leftover_tokens:
        print(f"   ⚠️  {len(leftover_tokens)} tokens não decodificados!")
        for tid in leftover_tokens[:5]:
            tid_int = int(tid, 16)
            in_decoder = tid_int in ld.decoder
            print(f"      Token 0x{tid} ({tid_int}): {'✅ no decoder' if in_decoder else '❌ AUSENTE do decoder'}")
    else:
        print(f"   ✅ Todos os tokens foram decodificados")


if __name__ == "__main__":
    diagnose()