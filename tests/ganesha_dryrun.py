# tests/ganesha_dryrun.py
# -*- coding: utf-8 -*-
"""DRY-RUN do Ganesha — sem GUI, sem gravar. Mostra via0 + fuzzy + gate.
Uso: python tests/ganesha_dryrun.py"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DB = ROOT / "data" / "thoth_zstd_v8.db"
from src.houses.benzaiten_gui.ganesha_index import SuggestionIndex

CASES = [
    ("litography", ["Lithopone", "Lithium", "Litmus",
                    "photolithography", "nanolithography"],
     ["Zincography", "Polarography", "Chromatography", "Glowmatography"]),
    ("lithog",     ["Lithopone", "Lithium"], ["Zincography", "Polarography"]),
    ("oxid",       ["Oxide"], []),
    ("cromatography", ["Chromatography", "chromatography"], []),
]
BAR, THIN = "═" * 78, "─" * 78


def main():
    if not DB.exists():
        print(f"❌ banco não encontrado: {DB}"); return 1
    idx = SuggestionIndex(str(DB)); idx._build()
    for q, want_any, want_none in CASES:
        print(f"\n{BAR}\n  QUERY: {q!r}\n{THIN}")
        print(f"  VIA 0 (autocompletar): {idx.autocomplete(q, 5)}")
        print(f"  {'título':<32} {'seq':>5} {'cnt':>5} {'hd':>3} "
              f"{'len':>4} {'tfidf':>5} {'pref':>4} {'FINAL':>6} ok")
        for title, seq, cnt, head, sl, st, sp, fin, plaus in idx.explain(q, 8):
            ok = plaus and fin >= idx.CUTOFF
            mark = "✔" if ok else ("✗" if not plaus else "·")
            print(f"  {mark} {title[:31]:<31} {seq:5.2f} {cnt:5.2f} {head:3d} "
                  f"{sl:4.2f} {st:5.2f} {sp:4.2f} {fin:6.2f}  "
                  f"{'✓' if plaus else '—'}")
        chips = idx.suggest(q, 5)
        print(f"  → CHIPS na GUI: {chips}")
        ok_w = any(w.lower() in " ".join(chips).lower() for w in want_any) if want_any else True
        ok_n = not any(b in chips for b in want_none)
        print(f"  termômetro  radical? {'✔' if ok_w else '✗'}   "
              f"sem sufixo-ruído? {'✔' if ok_n else '✗'}")
    print(f"\n{BAR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())