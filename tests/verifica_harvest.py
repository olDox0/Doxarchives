# tests/verifica_harvest.py — árbitro: conta o que REALMENTE está no banco
# -*- coding: utf-8 -*-
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "data" / "thoth_zstd_v8.db"
c = sqlite3.connect(str(DB))

total = c.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
n_rt  = c.execute("SELECT COUNT(*) FROM articles "
                  "WHERE real_title IS NOT NULL AND LENGTH(real_title) > 0").fetchone()[0]
n_cat = c.execute("SELECT COUNT(*) FROM articles "
                  "WHERE categories IS NOT NULL AND categories LIKE '|%'").fetchone()[0]

print(f"  total de artigos        : {total:,}")
print(f"  real_title preenchidos  : {n_rt:,}")
print(f"  categories preenchidos  : {n_cat:,}")
print()
print("  amostras COM categoria:")
for r in c.execute("SELECT id, real_title, categories FROM articles "
                   "WHERE categories LIKE '|%' LIMIT 6"):
    print(f"     #{r[0]}  {r[1]!r}  {r[2]}")
print()
print("  amostras de real_title (sem categoria):")
for r in c.execute("SELECT id, real_title FROM articles "
                   "WHERE real_title IS NOT NULL AND LENGTH(real_title) > 0 "
                   "AND (categories IS NULL OR categories = '') LIMIT 4"):
    print(f"     #{r[0]}  {r[1]!r}")
c.close()