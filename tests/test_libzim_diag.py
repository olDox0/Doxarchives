# test_libzim_diag.py
# -*- coding: utf-8 -*-
"""
🔬 Diagnóstico Forense do python-libzim.
Descobre exatamente onde a biblioteca está falhando.
"""
import sys
import os
from pathlib import Path

def main():
    print("🔬 [LIBZIM DIAG] Iniciando diagnóstico...")
    print(f"   Python: {sys.version}")
    print(f"   OS: {os.name}")

    # 1. Teste de Importação
    print("\n📦 [STEP 1] Testando importação do libzim...")
    try:
        import libzim
        print(f"   ✅ libzim importado com sucesso (versão: {libzim.__version__ if hasattr(libzim, '__version__') else 'desconhecida'})")
    except ImportError as e:
        print(f"   ❌ FALHA NA IMPORTAÇÃO: {e}")
        print("   → O python-libzim não está instalado corretamente no venv.")
        print("   → Execute: pip install libzim")
        sys.exit(1)
    except Exception as e:
        print(f"   ❌ ERRO INESPERADO AO IMPORTAR: {type(e).__name__}: {e}")
        sys.exit(1)

    # 2. Teste de Submódulos
    print("\n📦 [STEP 2] Testando submódulos (reader, search)...")
    try:
        from libzim.reader import Archive
        print("   ✅ libzim.reader.Archive disponível")
    except ImportError as e:
        print(f"   ❌ FALHA: libzim.reader não encontrado: {e}")
        sys.exit(1)

    # 3. Teste de Abertura de Arquivo
    print("\n📂 [STEP 3] Testando abertura de um ZIM real...")
    zim_candidates = [
        Path("data/zim/wikipedia_en_chemistry_nopic_2026-04.zim"),
        Path("data/zim/wikipedia_pt_computer_maxi_2026-01.zim"),
    ]

    zim_path = None
    for candidate in zim_candidates:
        if candidate.exists():
            zim_path = candidate
            break

    if not zim_path:
        print("   ❌ Nenhum arquivo ZIM encontrado em data/zim/")
        sys.exit(1)

    print(f"   📂 Alvo: {zim_path.name} ({zim_path.stat().st_size / 1024 / 1024:.1f} MB)")

    try:
        print("   ⏳ Abrindo arquivo (isso pode levar alguns segundos)...")
        archive = Archive(str(zim_path))
        print(f"   ✅ Arquivo aberto com sucesso!")
        print(f"   📊 Total de entradas: {archive.entry_count:,}")
        
        # 4. Teste de Leitura de Artigo
        print("\n📖 [STEP 4] Testando leitura do primeiro artigo válido...")
        found = 0
        for i in range(min(archive.entry_count, 200)):
            try:
                entry = archive.get_entry_by_id(i)
                if entry.is_redirect:
                    continue
                item = entry.get_item()
                if not item:
                    continue
                path = entry.path
                if path.endswith('.html') or '/A/' in path:
                    found += 1
                    title = entry.title
                    size = item.size
                    print(f"   ✅ [{found}] {title[:50]:<50} | {path[:40]:<40} | {size:>8} bytes")
                    
                    # Testa leitura do conteúdo
                    content = item.content
                    if hasattr(content, 'tobytes'):
                        preview = content.tobytes()[:100].decode('utf-8', errors='ignore')
                        print(f"      Preview: {preview[:80]}...")
                    elif hasattr(content, '__bytes__'):
                        preview = bytes(content)[:100].decode('utf-8', errors='ignore')
                        print(f"      Preview: {preview[:80]}...")
                    else:
                        print(f"      ⚠️  Tipo de conteúdo desconhecido: {type(content)}")
                    
                    if found >= 3:
                        break
            except Exception as e:
                continue
        
        if found == 0:
            print("   ⚠️  Nenhum artigo HTML encontrado nas primeiras 200 entradas.")
            print("   O ZIM pode ter um formato diferente ou estar vazio.")
        else:
            print(f"\n🏆 [SUCESSO] python-libzim está 100% operacional! {found} artigos lidos.")
            
    except Exception as e:
        print(f"   ❌ FALHA AO ABRIR ZIM: {type(e).__name__}: {e}")
        print("\n   🔍 DIAGNÓSTICO PROVÁVEL:")
        if "DLL" in str(e) or "library" in str(e).lower():
            print("   → O python-libzim requer bibliotecas C++ nativas (libzim.dll, libzstd.dll).")
            print("   → No Windows, o wheel pode não incluir todas as dependências.")
            print("   → SOLUÇÃO: Usar o Caminho C (Bridge C++ via Metalcraft) em vez do python-libzim.")
        elif "Invalid" in str(e) or "corrupt" in str(e).lower():
            print("   → O arquivo ZIM pode estar corrompido ou em um formato não suportado.")
        else:
            print("   → Erro inesperado. Verifique a versão do libzim (3.12.0) e a compatibilidade com Python 3.12.")
        
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
