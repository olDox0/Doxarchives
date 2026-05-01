# -*- coding: utf-8 -*-
# engine/processor/native_helper.py
"""
NativeHelper — Bridge for C/ASM Acceleration.
Compliance: PASC 8.9 (Fail-Control), PASC 8.17 (Protected Architecture).
"""
import ctypes
import os
import sys
from pathlib import Path

class NativeAccelerator:
    """
    Manages the loading and execution of native binary functions.
    Implements a safe-fail mechanism for cross-platform compatibility.
    """

    def __init__(self):
        self.lib = None
        self._load_library()

    def _load_library(self):
        """Attempts to load the compiled DLL/SO (PASC 8.15)."""
        root = Path(__file__).resolve().parent.parent.parent
        ext = ".dll" if os.name == "nt" else ".so"
        lib_path = root / "native" / f"doxaccel{ext}"

        if not lib_path.exists():
            return

        try:
            self.lib = ctypes.CDLL(str(lib_path))
            
            # Setup: strip_html_native
            # size_t strip_html_native(const char* input, size_t input_len, char* output)
            self.lib.strip_html_native.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
            self.lib.strip_html_native.restype = ctypes.c_size_t

            # Setup: fast_decode_varint_native
            # uint64_t fast_decode_varint_native(const unsigned char* buffer, uint32_t* bytes_read)
            self.lib.fast_decode_varint_native.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint32)]
            self.lib.fast_decode_varint_native.restype = ctypes.c_uint64
            
        except Exception as e:
            # PASC 8.1: Diagnostic log of failure
            print(f"⚠️ [ACCEL] Erro ao carregar aceleração nativa: {e}")
            self.lib = None

    def strip_html(self, html_text: str) -> str:
        """
        High-speed HTML stripping via C.
        PASC 6.4: Bypasses Python's slow Regex engine.
        """
        if not self.lib or not html_text:
            return None # Trigger pure Python fallback in text_utils.py

        input_bytes = html_text.encode('utf-8', errors='ignore')
        # Allocate output buffer (PASC 6.14: Buffer reuse or same-size allocation)
        output_buffer = ctypes.create_string_buffer(len(input_bytes) + 1)
        
        new_len = self.lib.strip_html_native(
            input_bytes, 
            len(input_bytes), 
            output_buffer
        )
        
        return output_buffer.value.decode('utf-8', errors='ignore')

    def fast_decode_varint(self, buffer_slice: bytes):
        """
        Decodes varint using C/ASM implementation.
        """
        if not self.lib:
            return None, 0

        bytes_read = ctypes.c_uint32(0)
        result = self.lib.fast_decode_varint_native(
            buffer_slice, 
            ctypes.byref(bytes_read)
        )
        
        return result, bytes_read.value

# Singleton instance for global access (PASC 8.12)
accel = NativeAccelerator()