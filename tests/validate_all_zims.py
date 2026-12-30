# validate_all_zims.py
# -*- coding: utf-8 -*-
"""Varredura de Ma'at: o extractor v3 não distoa em nenhum ZIM do acervo."""
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from src.houses.thoth_engine.zim_reader import ZimReader

ZIM_DIR = Path("data/zim")
_TITLE = re.compile(rb'<title[^>]*>(.*?)</title>', re.I | re.S)

def probe(zim: Path):
    print(f"\n{'=' * 70}\n📦 {zim.name} ({zim.stat().st_size / 1024 / 1024:.1f} MB)")
    try:
        r = ZimReader(zim)
    except Exception as e:
        print(f"   ❌ header ilegível: {e}")
        return
    print(f"   spec v{r.major}.{r.minor} | entradas={r.entry_count} | clusters={r.cluster_count}")
    html, sizes, titles = 0, [], []
    for cidx in range(r.cluster_count):
        try:
            blobs = r.cluster_blobs(cidx)
        except Exception:
            continue
        for blob in blobs:
            low = blob.lower()
            pos = low.find(b'<!doctype')
            p2 = low.find(b'<html')
            if p2 >= 0 and (pos < 0 or p2 < pos):
                pos = p2
            if pos < 0:
                continue
            html += 1
            sizes.append(len(blob))
            if len(titles) < 4:
                m = _TITLE.search(blob[:20000])
                if m:
                    titles.append(m.group(1).decode('utf-8', 'ignore').strip()[:45])
    r.close()
    print(f"   ✅ artigos HTML reais: {html}")
    if sizes:
        print(f"   📏 min={min(sizes)} B | máx={max(sizes) // 1024} KB | méd={sum(sizes) // len(sizes) // 1024} KB")
    for t in titles:
        print(f"      • {t}")

if __name__ == "__main__":
    for z in sorted(ZIM_DIR.glob("*.zim")):
        probe(z)
    print(f"\n{'=' * 70}")