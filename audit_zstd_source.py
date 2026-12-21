
import sqlite3
from pathlib import Path
from collections import Counter

DB = Path("data/thoth.db")

if not DB.is_file():
    raise SystemExit(f"Banco não encontrado: {DB}")

conn = sqlite3.connect(
    DB.resolve().as_uri() + "?mode=ro",
    uri=True,
)

try:
    print("=== INTEGRIDADE SQLITE ===")
    print(conn.execute("PRAGMA integrity_check").fetchone()[0])

    print("\n=== ESTRUTURA ===")
    for row in conn.execute("PRAGMA table_info(articles)"):
        print(row)

    print("\n=== ESTATÍSTICAS ===")
    row = conn.execute("""
        SELECT
            COUNT(*),
            SUM(raw_size),
            SUM(length(compressed_content)),
            MIN(id),
            MAX(id)
        FROM articles
    """).fetchone()

    print("Artigos:", row[0])
    print("Raw bytes:", row[1])
    print("Compressed bytes:", row[2])
    print("ID mínimo:", row[3])
    print("ID máximo:", row[4])

    print("\n=== FORMATOS DOS BLOBS ===")

    formats = Counter()

    for (blob,) in conn.execute(
        "SELECT compressed_content FROM articles"
    ):
        if not blob:
            formats["EMPTY"] += 1
        elif blob[:4] == b"\x28\xb5\x2f\xfd":
            formats["ZSTD_RAW"] += 1
        elif blob[:1] == b"\x00":
            formats["FLAG_LEGACY"] += 1
        elif blob[:1] == b"\x01":
            formats["FLAG_PATTERN"] += 1
        else:
            formats["UNKNOWN_" + blob[:4].hex()] += 1

    for name, count in formats.items():
        print(f"{name}: {count}")

    print("\n=== FTS5 ===")
    print(
        "Entradas:",
        conn.execute(
            "SELECT COUNT(*) FROM articles_fts"
        ).fetchone()[0],
    )

    print("\n=== AMOSTRAS ===")

    for row in conn.execute("""
        SELECT id, title, raw_size,
               length(compressed_content),
               hex(substr(compressed_content, 1, 8))
        FROM articles
        ORDER BY id
        LIMIT 10
    """):
        print(row)

finally:
    conn.close()
