# src/houses/typhon_chaos/probes.py
# -*- coding: utf-8 -*-
"""
TYPHON PROBES — detectores que rodam contra o sistema VIVO.
===========================================================
Injectors forjam falhas (prova de sensibilidade); probes interrogam a
realidade. Falha silenciosa só morre de probe — esta é a lente da
evaporação: censo de três vias ZIM (diretório) → Correia → Hades.
• ZIM vs Correia : artigos que o extractor deixou evaporar (except: pass,
                   fronteira de chunk, clusters > limite)
• Correia vs Hades: artigos que a correia entregou mas o Hades não guardou
Caro por natureza (varre clusters) — roda sob --probe / TYPHON_LIVE_CENSO=1.
"""
import sqlite3
from pathlib import Path

_DATA = Path(__file__).resolve().parents[3] / "data"

# pares (ZIM, banco) conhecidos do acervo
PARES_PADRAO = (
    ("wikipedia_pt_computer_maxi_2026-01.zim", "thoth_zstd_v8.db"),
    ("wikipedia_en_chemistry_nopic_2026-04.zim", "thoth_chem.db"),
)


def _count_zim_truth(zim_path) -> int:
    """Verdade independente: blobs-HTML pela tabela de clusters (ZimReader)."""
    from src.houses.thoth_engine.zim_reader import ZimReader
    r = ZimReader(str(zim_path))
    truth = 0
    for c in range(r.cluster_count):
        try:
            blobs = r.cluster_blobs(c)
        except Exception:
            continue
        for b in blobs:
            low = b.lower()
            if b"<html" in low or b"<!doctype" in low:
                truth += 1
    r.close()
    return truth


def _count_belt(zim_path) -> int:
    """O que a correia atual entregaria (extractor vivo)."""
    from src.houses.thoth_engine.extractor import ZIMExtractor
    return sum(1 for _ in ZIMExtractor(str(zim_path)).yield_articles())


def _count_db(db_path) -> int:
    conn = sqlite3.connect(str(db_path))
    n = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    conn.close()
    return n


def compare_census(truth: int, got: int):
    """Detector puro (rápido): usado também como prova de sensibilidade."""
    missing = truth - got
    if missing > 0:
        return f"censo: {missing} artigos evaporados (ZIM={truth}, DB={got})"
    return None


def census_pair(zim_path, db_path) -> list:
    """Censo de três vias; retorna sintomas (lista vazia = mundo íntegro)."""
    truth = _count_zim_truth(zim_path)
    belt = _count_belt(zim_path)
    got = _count_db(db_path)
    out = []
    evap = truth - belt
    if evap > 0:
        out.append(f"censo: {evap} artigos evaporados no extractor "
                   f"(ZIM={truth}, correia={belt})")
    perda = belt - got
    if perda > 0:
        out.append(f"censo: {perda} artigos evaporados no Hades "
                   f"(correia={belt}, DB={got})")
    return out


def run_all_probes(verbose=True) -> list:
    """Roda o censo em todos os pares conhecidos; agrega sintomas."""
    achados = []
    for zim_name, db_name in PARES_PADRAO:
        zim, db = _DATA / "zim" / zim_name, _DATA / db_name
        if not zim.exists() or not db.exists():
            continue
        if verbose:
            print(f"   🔬 censo: {zim_name} ↔ {db_name} …")
        for sintoma in census_pair(zim, db):
            achados.append(sintoma)
            if verbose:
                print(f"      🛑 {sintoma}")
    return achados