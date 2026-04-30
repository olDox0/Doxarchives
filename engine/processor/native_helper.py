# -*- coding: utf-8 -*-
# engine/processor/native_helper.py
import ctypes, os
from pathlib import Path

class NativeAccelerator:
    def __init__(self):
        base_path = Path(__file__).resolve().parent.parent.parent
        dll_path = base_path / "native" / "doxaccel.dll"
        self.lib = None # Inicializa como None primeiro

        try:
            # 1. Carrega a DLL
            self.lib = ctypes.CDLL(str(dll_path))
            
            # 2. Configura as assinaturas (Argtypes e Restype)
            # Isso é vital para o Python saber lidar com ponteiros de memória
            self.lib.nexus_cleaner_v5.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_char_p]
            self.lib.nexus_cleaner_v5.restype = ctypes.c_size_t
            
            self.lib.fast_encode_varint_native.argtypes = [ctypes.c_uint32, ctypes.c_char_p]
            self.lib.fast_encode_varint_native.restype = ctypes.c_uint32
            
            self.lib.nexus_entity_decoder.argtypes = [ctypes.c_char_p]
            self.lib.nexus_entity_decoder.restype = None
            
            self.lib.is_technical_junk.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
            self.lib.is_technical_junk.restype = ctypes.c_int
            
            print("   [NEXUS-CORE] Motor Nativo Sincronizado.")

            # 3. Agora sim, testa a integridade com os tipos já configurados
            try:
                print("   [NEXUS-CORE] Testando integridade do Kernel...")
                test_in = b"<html><body>Nexus Test</body></html>"
                # Buffers precisam ser grandes o suficiente para o input + null terminator
                p_out = ctypes.create_string_buffer(len(test_in) + 1)
                c_out = ctypes.create_string_buffer(len(test_in) + 1)
                
                self.lib.nexus_cleaner_v5(test_in, len(test_in), p_out, c_out)
                print("   [NEXUS-CORE] Kernel validado com sucesso.")
            except Exception as e:
                print(f"   [!] KERNEL NATIVO FALHOU NO TESTE: {e}")
                self.lib = None # Desativa a DLL para usar fallback Python se necessário

        except Exception as e:
            print(f"   [!] Erro crítico ao carregar DLL: {e}")
            self.lib = None

    def strip_html(self, text):
        if not self.lib: return text
        b_in = text.encode('utf-8', errors='ignore')
        out = ctypes.create_string_buffer(len(b_in) + 1)
        self.lib.strip_html_native(b_in, len(b_in), out)
        return out.value.decode('utf-8', errors='ignore')

    def fast_decode_varint(self, buffer_slice):
        if not self.lib: return 0, 0
        bytes_consumed = ctypes.c_uint32(0)
        # Chamamos o wrapper C
        result = self.lib.fast_decode_varint_native(buffer_slice, ctypes.byref(bytes_consumed))
        return result, bytes_consumed.value

    def process_ultra(self, html_content):
        """Usa o Kernel V4 para limpar prosa e extrair código sem lixo de SPAN."""
        if not self.lib: return html_content, ""
        b_in = html_content.encode('utf-8', errors='ignore')
        p_out = ctypes.create_string_buffer(len(b_in) + 1)
        c_out = ctypes.create_string_buffer(len(b_in) + 1)
        self.lib.nexus_cleaner_v4(b_in, len(b_in), p_out, c_out)
        return p_out.value.decode('utf-8', errors='ignore'), c_out.value.decode('utf-8', errors='ignore')

    def detect_language(self, text):
        if not self.lib: return "unknown"
        b = text.encode('utf-8', errors='ignore')
        return self.lib.detect_lang_nexus(b, len(b)).decode('ascii')

    def process_nexus_ultra(self, html_content):
        if not self.lib: return html_content, [], "unknown"
        
        b_input = html_content.encode('utf-8', errors='ignore')
        len_in = len(b_input)
        
        # Buffers de saída
        p_out = ctypes.create_string_buffer(len_in + 1)
        c_out = ctypes.create_string_buffer(len_in + 1)
        code_count = ctypes.c_int(0)
        
        self.lib.nexus_cleaner_v2(b_input, len_in, p_out, c_out, ctypes.byref(code_count))
        
        prose = p_out.value.decode('utf-8', errors='ignore')
        code_raw = c_out.value.decode('utf-8', errors='ignore')
        
        # Se achou código, quebra os snippets pelo separador \n
        snippets = []
        if code_count.value > 0:
            for s in code_raw.split('\n'):
                if len(s.strip()) > 30:
                    snippets.append({
                        'code': s.strip(),
                        'lang': self.detect_language_fast(s), # Usa o outro kernel C
                        'desc': "Extraído via Nexus Kernel" # Descrição rápida em C
                    })
                    
        return prose, snippets

    def decode_entities(self, text):
        if not self.lib: return text
        b = text.encode('utf-8', errors='ignore')
        buf = ctypes.create_string_buffer(b)
        self.lib.nexus_entity_decoder(buf)
        return buf.value.decode('utf-8', errors='ignore')

    def encode_varint(self, value):
        if not self.lib: return b""
        buf = ctypes.create_string_buffer(5)
        size = self.lib.fast_encode_varint_native(value, buf)
        return buf.raw[:size]

    def process_ultra_v5(self, html):
        if not self.lib: return html, ""
        b_in = html.encode('utf-8', errors='ignore')
        p_out = ctypes.create_string_buffer(len(b_in) + 1)
        c_out = ctypes.create_string_buffer(len(b_in) + 1)
        self.lib.nexus_cleaner_v5(b_in, len(b_in), p_out, c_out)
        return p_out.value.decode('utf-8', errors='ignore'), c_out.value.decode('utf-8', errors='ignore')

accel = NativeAccelerator()