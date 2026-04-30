# -*- coding: utf-8 -*-
# engine/processor/text_utils.py
import re
import html
from engine.processor.native_helper import accel

# Padrões de ruído pesado
_RE_NOISE = [
    re.compile(r'<(script|style|nav|footer|header|aside)[^>]*>.*?</\1>', re.DOTALL | re.IGNORECASE),
    re.compile(r'<(?!p|h1|h2|h3|li|strong|code|b|i)[^>]+>'), # Remove tags, exceto as semânticas
]

def clean_html(html):
    """Transforma HTML em texto limpo e semântico para o LLM."""
    if not html: return ""
    
    # 1. Remove ruído
    text = html
    for reg in _RE_NOISE:
        text = reg.sub(' ', text)
    
    # 2. Converte cabeçalhos simples para Markdown (ajuda o LLM)
    text = re.sub(r'<h[1-3][^>]*>(.*?)</h[1-3]>', r'\n# \1\n', text)
    text = re.sub(r'<li>(.*?)</li>', r'\n - \1', text)
    
    # 3. Limpeza final de tags e espaços
    text = re.compile(r'<[^>]+>').sub(' ', text)
    text = ' '.join(text.split())
    
    # 4. Remove múltiplos Newlines
    text = re.sub(r'\n\s*\n', '\n\n', text)
    
    return text.strip()
    
def detect_language(code):
    """Heurística Nexus simplificada (Complexity < 10)."""
    c = code.lower()
    # Tabela de assinaturas para busca branchless-like
    signatures = {
        'python': ['def ', 'import ', 'elif '],
        'cpp': ['#include', 'std::', 'uint32_t'],
        'java': ['public class', 'system.out'],
        'sql': ['select ', 'insert ', 'create table'],
        'bash': ['#!/bin', 'grep ', 'sudo '],
        'json': ['{"', '": ']
    }
    
    for lang, tokens in signatures.items():
        if any(token in c for token in tokens):
            return lang
    return 'unknown'

def extract_code_with_desc(html_content):
    """Extrai snippets e descrições limpando o lixo da Wikipedia/StackExchange."""
    pattern = re.compile(r'(?:<p>(.*?)</p>)?\s*<(pre|code)[^>]*>(.*?)</\1>', re.DOTALL | re.IGNORECASE)
    matches = pattern.finditer(html_content)
    snippets = []
    for m in matches:
        # Limpeza via C-Accel + Decodificação via ASM
        clean_desc = accel.strip_html(m.group(1) or "")
        clean_code = accel.strip_html(m.group(3))
        decoded_code = accel.decode_entities(clean_code) # Usa o Kernel ASM
        
        if len(decoded_code) > 50:
            snippets.append({
                'code': decoded_code,
                'lang': detect_language(decoded_code),
                'desc': html.unescape(clean_desc)[:250]
            })
    return snippets

def extract_code_blobs(html_content):
    import re
    import html
    pattern = re.compile(r'<(pre|code)[^>]*>(.*?)</\1>', re.DOTALL | re.IGNORECASE)
    matches = pattern.findall(html_content)
    
    snippets = []
    for m in matches:
        raw_code = accel.strip_html(m[1])
        # Decodifica entidades para o código ficar limpo (ex: &lt; vira <)
        clean_code = html.unescape(raw_code).strip()
        
        if len(clean_code) > 40:
            # detect_language deve estar definida neste arquivo
            lang = detect_language(clean_code) 
            snippets.append({'code': clean_code, 'lang': lang})
    return snippets

def clean_html_prose(html_str):
    if not html_str: return ""
    text = accel.strip_html(html_str)
    
    # Validação de Densidade via C
    if hasattr(accel.lib, 'get_text_density'):
        b = text.encode('utf-8', errors='ignore')
        # Só descarta se for lixo binário óbvio (muitos caracteres estranhos)
        if accel.lib.get_text_density(b, len(b)) > 80:
            return ""

    return ' '.join(text.split())

def extract_code_blocks(html):
    """Extrai blocos de código antes da limpeza pesada."""
    # Procura por conteúdos entre tags <pre> ou <code>
    code_pattern = re.compile(r'<(pre|code)[^>]*>(.*?)</\1>', re.DOTALL | re.IGNORECASE)
    blocks = code_pattern.findall(html)
    return [b[1] for b in blocks if len(b[1]) > 20]

def clean_html_for_text(html):
    """Limpeza para busca de texto (Usa o Acelerador C)."""
    if not html: return ""
    text = accel.strip_html(html)
    return ' '.join(text.split())

def clean_code_block(code_html):
    """Limpeza específica para código (Preserva a estrutura)."""
    # Remove tags HTML mas mantém Newlines e Tabs
    code = accel.strip_html(code_html)
    return code.strip()