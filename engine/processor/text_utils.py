# -*- coding: utf-8 -*-
# engine/processor/text_utils.py
"""
TextUtils — Semantic cleaning and code extraction.
Compliance: PASC 6.4 (Well-Processing), PASC 6.3 (UTF-8).
"""
import re
import html

# Pre-compiled patterns to avoid re-parsing in loops (PASC 6.9)
_RE_SCRIPTS = re.compile(r'<(script|style|nav|footer|header|aside)[^>]*>.*?</\1>', re.DOTALL | re.IGNORECASE)
_RE_TAGS = re.compile(r'<[^>]+>')
_RE_CODE = re.compile(r'<(pre|code)[^>]*>(.*?)</\1>', re.DOTALL | re.IGNORECASE)
_RE_WHITESPACE = re.compile(r'\s+')

def detect_language(code_text: str) -> str:
    """Fast heuristic for language detection on N2808 hardware."""
    code = code_text.lower()
    
    # Python detection
    if any(x in code for x in ['def ', 'import ', 'elif ', 'print(']) and ':' in code:
        return 'python'
    
    # C/C++ detection
    if any(x in code for x in ['#include', 'int main', 'printf', 'std::', 'void ']):
        return 'cpp'
    
    # Web/JS detection
    if any(x in code for x in ['function ', 'var ', 'const ', '=>', 'document.']):
        return 'javascript'
    
    # Chemistry specific (LaTeX/SMILES detection)
    if any(x in code for x in ['\\begin{', '\\ce{', '\\rightarrow']):
        return 'latex_chem'

    return 'unknown'

def clean_html_prose(html_content: str) -> str:
    """
    Transforms HTML into clean prose for the search index.
    Attempts to use Native Accelerator first (PASC 8.17).
    """
    if not html_content:
        return ""

    # Try to use C-Native Accelerator (PASC 8.11)
    try:
        from engine.processor.native_helper import accel
        if accel.lib:
            return accel.strip_html(html_content)
    except (ImportError, AttributeError):
        pass

    # Fallback to Regex (Pure Python)
    text = _RE_SCRIPTS.sub(' ', html_content)
    
    # Convert headers to a simpler format for semantic weight
    text = re.sub(r'<h[1-3][^>]*>(.*?)</h[1-3]>', r'\n# \1\n', text)
    
    # Remove all remaining tags
    text = _RE_TAGS.sub(' ', text)
    
    # Unescape HTML entities (&lt; -> <)
    text = html.unescape(text)
    
    # Deterministic whitespace collapse
    return _RE_WHITESPACE.sub(' ', text).strip()

def extract_code_blobs(html_content: str) -> list:
    """
    Extracts code blocks before destructive tag stripping occurs.
    Returns a list of dicts: {'code': str, 'lang': str}
    """
    matches = _RE_CODE.findall(html_content)
    snippets = []
    
    for tag_name, raw_code in matches:
        # Strip internal tags inside code (e.g. <span> in syntax highlighting)
        clean_code = _RE_TAGS.sub('', raw_code)
        clean_code = html.unescape(clean_code).strip()
        
        # PASC 6.4: Only store significant snippets
        if len(clean_code) > 30:
            lang = detect_language(clean_code)
            snippets.append({
                'code': clean_code,
                'lang': lang
            })
            
    return snippets

def create_search_tokens(text: str) -> list:
    """Minimalistic tokenizer for the Inverted Index."""
    # Split by non-alphanumeric, filter small words
    tokens = re.findall(r'\b\w{3,}\b', text.lower())
    return list(set(tokens)) # Unique tokens per document