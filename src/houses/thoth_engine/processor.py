# src/houses/thoth_engine/processor.py
# -*- coding: utf-8 -*-
"""Módulo processor.py - A Ponte Híbrida (Python <-> C)"""
import os
import ctypes
import re as _re
from pathlib import Path
from html import unescape as _html_unescape

_COM          = _re.compile(r'<!--.*?-->', _re.S)
_SCRIPT_STYLE = _re.compile(r'<(script|style)\b[^>]*>.*?</\1>', _re.I | _re.S)
_BLOCK_TAG    = _re.compile(
    r'</?(?:p|div|li|h[1-6]|tr|td|th|br|hr|section|article|blockquote|ul|ol|'
    r'table|thead|tbody|tfoot|dd|dt|pre|figure|figcaption|nav|header|footer|main)\b[^>]*/?>',
    _re.I)
_MATH_IMG_RE = _re.compile(r'<img[^>]*alt="([^"]*)"[^>]*>', _re.I)
_MATH_BLOCK_RE = _re.compile(r'<math\b.*?</math>', _re.I | _re.S)
_TAG_ANY = _re.compile(r'<[^>]+>')
_NL_RUN  = _re.compile(r'\n{3,}')

def strip_html_py(html: str) -> str:
    if not html:
        return ""
    maths = []

    def _stash(m):
        maths.append(m.group(0))
        return f"\x01M{len(maths)-1}\x01"

    html = _MATH_BLOCK_RE.sub(_stash, html)
    html = _MATH_IMG_RE.sub(lambda m: ' ⟦' + m.group(1) + '⟧ ', html)
    html = _COM.sub(' ', html)
    html = _SCRIPT_STYLE.sub(' ', html)
    html = _BLOCK_TAG.sub('\n', html)
    html = _TAG_ANY.sub(' ', html)
    html = _re.sub(r' +', ' ', html)
    html = _html_unescape(html)
    html = html.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

    # ── NORMALIZAÇÃO DE NEWLINES (correção) ──
    # 1. Remove espaços/tabs ao redor de newlines (limpa linhas vazias)
    html = _re.sub(r'[ \t]*\n[ \t]*', '\n', html)
    # 2. Colapsa 2+ newlines consecutivos em um único
    html = _re.sub(r'\n{2,}', '\n', html)

    for i, mm in enumerate(maths):
        html = html.replace(f"\x01M{i}\x01", mm)
    return html.strip()

class NativeAccelerator:
    """Gerencia o carregamento da DLL/SO do Thoth Engine."""
    def __init__(self):
        self.lib = None
        self._load_library()

    def _load_library(self):
        # O Metalcraft compila para a pasta 'bin/' na raiz do Silo
        root = Path(__file__).resolve().parents[3] 
        ext = ".dll" if os.name == "nt" else ".so"
        lib_path = root / "bin" / f"text_processor{ext}"
        
        if not lib_path.exists():
            print(f"⚠️ [ACCEL] Biblioteca nativa não encontrada em: {lib_path}")
            print("   Execute 'doxoade metal build' para forjar o acelerador.")
            return

        try:
            self.lib = ctypes.CDLL(str(lib_path))
            # Assinar strip_html_native
            self.lib.strip_html_native.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
            self.lib.strip_html_native.restype = ctypes.c_size_t
            # Assinar fast_tokenize_native
            self.lib.fast_tokenize_native.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
            self.lib.fast_tokenize_native.restype = ctypes.c_size_t
        except Exception as e:
            print(f"🚨 [ACCEL] Falha ao carregar biblioteca nativa: {e}")

    def strip_html(self, html_text: str) -> str:
        if not self.lib or not html_text: return ""
        input_bytes = html_text.encode('utf-8', errors='ignore')
        output_buffer = ctypes.create_string_buffer(len(input_bytes) + 1)
        new_len = self.lib.strip_html_native(input_bytes, len(input_bytes), output_buffer)
        return output_buffer.value.decode('utf-8', errors='ignore')

    def fast_tokenize(self, text: str) -> list:
        if not self.lib or not text: return []
        input_bytes = text.encode('utf-8', errors='ignore')
        output_buffer = ctypes.create_string_buffer(len(input_bytes) + 1)
        self.lib.fast_tokenize_native(input_bytes, len(input_bytes), output_buffer)
        clean_str = output_buffer.value.decode('utf-8', errors='ignore')
        return list(set(clean_str.split()))

# Instância global (Singleton) para evitar recarregar a DLL
accel = NativeAccelerator()