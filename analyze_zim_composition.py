# analyze_zim_composition.py
# -*- coding: utf-8 -*-
"""Analisa a composição do ZIM por tipo de conteúdo."""
import sys
from pathlib import Path
from collections import Counter, defaultdict

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.houses.thoth_engine.zim_reader import ZimReader
from utils.doxcolors import Fore, Style

def analyze(zim_path: str):
    print(f"\n{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
    print(f"{Fore.WHITE}🔬 ANÁLISE DE COMPOSIÇÃO DO ZIM{Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'═' * 70}{Style.RESET_ALL}")
    
    zim_size = Path(zim_path).stat().st_size
    print(f"\n   📦 Arquivo: {Path(zim_path).name}")
    print(f"   💾 Tamanho total: {zim_size / (1024*1024):.1f} MB")
    
    reader = ZimReader(zim_path)
    print(f"   📊 Entradas: {reader.entry_count}")
    print(f"   🧱 Clusters: {reader.cluster_count}")
    
    # Categorizar entradas por MIME
    mime_counter = Counter()
    mime_urls = defaultdict(list)
    html_count = 0
    image_count = 0
    other_count = 0
    
    print(f"\n   📋 Categorizando entradas...")
    for entry in reader.iter_entries():
        if entry.get("redirect"):
            continue
        mime = entry.get("mime_str", "unknown")
        url = entry.get("url", "")
        mime_counter[mime] += 1
        
        if "html" in mime.lower():
            html_count += 1
        elif any(x in mime.lower() for x in ("image", "png", "jpg", "jpeg", "gif", "svg", "webp")):
            image_count += 1
        else:
            other_count += 1
    
    total_entries = html_count + image_count + other_count
    
    print(f"\n   📊 DISTRIBUIÇÃO DE ENTRADAS:")
    print(f"      📄 HTML     : {html_count:>6} ({html_count/total_entries*100:.1f}%)")
    print(f"      🖼️  Imagens  : {image_count:>6} ({image_count/total_entries*100:.1f}%)")
    print(f"      📦 Outros   : {other_count:>6} ({other_count/total_entries*100:.1f}%)")
    
    # Estimar tamanho por categoria via amostragem de clusters
    print(f"\n   🔍 Amostrando clusters para estimar tamanhos...")
    import zstandard as zstd
    
    html_bytes_total = 0
    image_bytes_total = 0
    other_bytes_total = 0
    sampled_clusters = 0
    
    # Mapeia cluster -> mime types das entradas nele
    cluster_mimes = defaultdict(list)
    for entry in reader.iter_entries():
        if entry.get("redirect"):
            continue
        cluster_mimes[entry["cluster"]].append(entry.get("mime_str", ""))
    
    # Amostrar clusters e medir tamanho por MIME
    sample_size = min(reader.cluster_count, 50)
    sample_step = max(1, reader.cluster_count // sample_size)
    
    for cidx in range(0, reader.cluster_count, sample_step):
        try:
            blobs = reader.cluster_blobs(cidx)
            mimes_in_cluster = cluster_mimes.get(cidx, [])
            
            for i, blob in enumerate(blobs):
                blob_size = len(blob)
                mime = mimes_in_cluster[i] if i < len(mimes_in_cluster) else ""
                
                if "html" in mime.lower():
                    html_bytes_total += blob_size
                elif any(x in mime.lower() for x in ("image", "png", "jpg", "jpeg", "gif", "svg", "webp")):
                    image_bytes_total += blob_size
                else:
                    other_bytes_total += blob_size
                    
            sampled_clusters += 1
        except Exception:
            continue
    
    # Extrapolar para o total
    if sampled_clusters > 0:
        factor = reader.cluster_count / sampled_clusters
        html_est = html_bytes_total * factor
        image_est = image_bytes_total * factor
        other_est = other_bytes_total * factor
        total_content = html_est + image_est + other_est
        
        print(f"\n   📊 ESTIMATIVA DE CONTEÚDO (extrapolada de {sampled_clusters} clusters):")
        print(f"      📄 HTML     : {html_est/(1024*1024):>8.1f} MB ({html_est/total_content*100:.1f}%)")
        print(f"      🖼️  Imagens  : {image_est/(1024*1024):>8.1f} MB ({image_est/total_content*100:.1f}%)")
        print(f"      📦 Outros   : {other_est/(1024*1024):>8.1f} MB ({other_est/total_content*100:.1f}%)")
        print(f"      ─────────────────────────────────")
        print(f"      📦 Total    : {total_content/(1024*1024):>8.1f} MB")
        
        # Comparar com o DB
        db_path = Path("data/thoth_chem.db")
        if db_path.exists():
            db_size = db_path.stat().st_size
            print(f"\n   🎯 COMPARAÇÃO COM O BANCO:")
            print(f"      💾 DB atual          : {db_size/(1024*1024):.1f} MB")
            print(f"      📄 Conteúdo HTML     : {html_est/(1024*1024):.1f} MB")
            ratio = db_size / html_est * 100 if html_est > 0 else 0
            print(f"      📏 DB / HTML         : {ratio:.1f}%")
            if ratio < 50:
                print(f"      ✅ {Fore.GREEN}VITÓRIA ESTRATÉGICA: DB < 50% do conteúdo textual{Style.RESET_ALL}")
            else:
                print(f"      ⚠️  {Fore.YELLOW}DB >= 50% do conteúdo textual — margem para melhorar{Style.RESET_ALL}")
    
    reader.close()
    print(f"\n{'═' * 70}\n")

if __name__ == "__main__":
    zim = "data/zim/wikipedia_en_chemistry_maxi_2026-07.zim"
    if len(sys.argv) > 1:
        zim = sys.argv[1]
    analyze(zim)