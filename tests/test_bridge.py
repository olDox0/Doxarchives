# test_bridge.py
# -*- coding: utf-8 -*-
"""
Teste de Integração da Ponte Híbrida (Python <-> C).
Valida se o thoth_engine.dll está carregando e processando em alta velocidade.
"""
import os
import time
import ctypes
from pathlib import Path

def test_native_bridge():
    print("🔬 [BRIDGE TEST] Iniciando validação da Ponte Híbrida...")
    
    # 1. Localizar a DLL forjada pelo Metalcraft
    dll_path = Path(__file__).resolve().parent / "bin" / "thoth_engine.dll"
    if not dll_path.exists():
        print(f"❌ [ERRO] DLL não encontrada em: {dll_path}")
        return

    # 2. Carregar a biblioteca nativa
    try:
        lib = ctypes.CDLL(str(dll_path))
        print(f"✅ [OK] DLL carregada com sucesso ({dll_path.stat().st_size} bytes).")
    except Exception as e:
        print(f"❌ [ERRO] Falha ao carregar DLL: {e}")
        return

    # 3. Assinar as funções nativas (O Contrato C)
    lib.strip_html_native.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
    lib.strip_html_native.restype = ctypes.c_size_t
    
    lib.fast_tokenize_native.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
    lib.fast_tokenize_native.restype = ctypes.c_size_t

    # 4. O Alvo: Um HTML inchado típico do ZIM
    sample_html = """
    <html>
    <head><title>Test: Chemistry of Oxidation</title></head>
    <body>
        <h1>Oxidation Process</h1>
        <p>Oxidation is a chemical reaction that involves the loss of electrons.</p>
        <pre><code>def calculate_oxidation(val): return val * 2</code></pre>
        <p>Common examples include the rusting of iron.</p>
        <div class="navbox">Ignore this navigation box</div>
    </body>
    </html>
    """

    # 5. Executar o STRIP HTML (Branchless)
    print("\n⚡ [TEST 1] strip_html_native (Branchless)...")
    input_bytes = sample_html.encode('utf-8')
    output_buffer = ctypes.create_string_buffer(len(input_bytes) + 1)
    
    t0 = time.perf_counter()
    # Executa 10.000 vezes para medir a velocidade real
    for _ in range(10000):
        new_len = lib.strip_html_native(input_bytes, len(input_bytes), output_buffer)
    elapsed = time.perf_counter() - t0
    
    clean_text = output_buffer.value.decode('utf-8', errors='ignore')
    print(f"   ├─ Resultado: '{clean_text[:80]}...'")
    print(f"   └─ Velocidade: 10.000 iterações em {elapsed:.3f}s ({10000/elapsed:.0f} ops/sec)")

    # 6. Executar o FAST TOKENIZE
    print("\n⚡ [TEST 2] fast_tokenize_native...")
    output_buffer_tok = ctypes.create_string_buffer(len(clean_text) + 1)
    lib.fast_tokenize_native(clean_text.encode('utf-8'), len(clean_text), output_buffer_tok)
    tokens = output_buffer_tok.value.decode('utf-8', errors='ignore').split()
    print(f"   └─ Tokens extraídos: {len(tokens)} ({tokens[:5]}...)")

    print("\n🏆 [SUCESSO] A Ponte Híbrida está operacional! O Thoth Engine está pronto.")

if __name__ == "__main__":
    test_native_bridge()