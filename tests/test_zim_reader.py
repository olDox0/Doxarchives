# test_zim_reader.py
# -*- coding: utf-8 -*-
"""
Teste Incremental: Valida a leitura do ZIM com python-libzim 3.12.0
"""
import os
import time
from pathlib import Path

def test_zim_connection():
    print("🔬 [ZIM TEST] Validando conexão com python-libzim...")
    
    # 1. Descobre um ZIM para teste
    # (Ajuste este caminho para um ZIM pequeno que você tenha)
    zim_candidates = [
        Path("data/zim/wikipedia_en_chemistry_nopic_2026-04.zim"),
        Path("../Doxarchives/data/zim/wikipedia_en_chemistry_nopic_2026-04.zim"),
    ]
    
    zim_path = None
    for candidate in zim_candidates:
        if candidate.exists():
            zim_path = candidate
            break
    
    if not zim_path:
        print("❌ [ERRO] Nenhum arquivo ZIM encontrado para teste.")
        print("   Copie um ZIM pequeno para data/zim/ e tente novamente.")
        return
    
    print(f"   📂 Alvo: {zim_path.name} ({zim_path.stat().st_size / 1024 / 1024:.1f} MB)")
    
    # 2. Tenta abrir com libzim
    try:
        from libzim.reader import Archive
        t0 = time.perf_counter()
        archive = Archive(str(zim_path))
        t1 = time.perf_counter()
        
        total_entries = archive.entry_count
        print(f"   ✅ [OK] Arquivo aberto em {(t1-t0)*1000:.1f}ms")
        print(f"   📊 Total de entradas: {total_entries:,}")
        
        # 3. Tenta ler os primeiros 5 artigos
        print(f"\n   🔍 Lendo primeiras 5 entradas...")
        count = 0
        for i in range(min(total_entries, 100)):  # Escaneia até 100 para achar 5 válidos
            try:
                entry = archive.get_entry_by_id(i)
                if entry.is_redirect:
                    continue
                
                item = entry.get_item()
                if not item:
                    continue
                
                path = entry.path
                title = entry.title
                content_size = item.size
                
                # Só mostra se for HTML (artigo real)
                if path.endswith('.html') or '/A/' in path:
                    count += 1
                    print(f"   ├─ [{count}] {title[:50]:<50} | {path[:40]:<40} | {content_size:>8} bytes")
                    
                    # Testa a leitura do conteúdo (só os primeiros 200 bytes)
                    content_bytes = item.content
                    if hasattr(content_bytes, 'tobytes'):
                        preview = content_bytes.tobytes()[:200].decode('utf-8', errors='ignore')
                    else:
                        preview = str(content_bytes)[:200]
                    
                    if count >= 5:
                        break
                        
            except Exception as e:
                continue
        
        if count == 0:
            print("   ⚠️  Nenhuma entrada HTML encontrada nas primeiras 100 posições.")
            print("   O ZIM pode ter um formato diferente ou estar vazio.")
        else:
            print(f"\n   🏆 [SUCESSO] python-libzim operacional! {count} artigos lidos.")
            print(f"   🚀 O Extractor está pronto para o pipeline completo.")
            
    except ImportError as e:
        print(f"   ❌ [ERRO] Falha ao importar libzim: {e}")
        print("   Execute: pip install libzim")
    except Exception as e:
        print(f"   ❌ [ERRO] Falha ao abrir ZIM: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_zim_connection()