
import sqlite3
from pathlib import Path
from collections import Counter
import zstandard as zstd

DB = Path("data/thoth.db")
SAMPLES = 200

if not DB.is_file():
    raise SystemExit(f"Banco não encontrado: {DB}")

conn = sqlite3.connect(
    DB.resolve().as_uri() + "?mode=ro",
    uri=True,
)

try:
    print("=== AMOSTRAS ===")

    rows = conn.execute("""
        SELECT id, compressed_content, raw_size
        FROM articles
        WHERE compressed_content IS NOT NULL
        ORDER BY id
        LIMIT ?
    """, (SAMPLES,)).fetchall()

    print("Artigos selecionados:", len(rows))

    if not rows:
        raise SystemExit("Nenhuma amostra disponível.")

    candidates = [None]
    candidates.extend(sorted(Path("data").rglob("*.zdict")))

    print("\n=== TESTE DE DICIONARIOS ===")

    for path in candidates:
        name = str(path) if path else "SEM_DICIONARIO"

        try:
            if path:
                dictionary = zstd.ZstdCompressionDict(
                    path.read_bytes()
                )
                dctx = zstd.ZstdDecompressor(
                    dict_data=dictionary
                )
            else:
                dctx = zstd.ZstdDecompressor()

            stats = Counter()

            for article_id, blob, raw_size in rows:
                try:
                    data = dctx.decompress(blob)
                    data.decode("utf-8", errors="strict")

                    if len(data) == raw_size:
                        stats["OK"] += 1
                    else:
                        stats["SIZE_MISMATCH"] += 1

                except (zstd.ZstdError, UnicodeDecodeError):
                    stats["ERROR"] += 1

            print(f"\n{name}")
            print("  OK:", stats["OK"])
            print("  SIZE_MISMATCH:", stats["SIZE_MISMATCH"])
            print("  ERROR:", stats["ERROR"])

        except Exception as exc:
            print(f"\n{name}: {exc}")

    print("\n=== ESPACO SQLITE ===")

    try:
        for name, size in conn.execute("""
            SELECT name, SUM(pgsize)
            FROM dbstat
            GROUP BY name
            ORDER BY SUM(pgsize) DESC
        """):
            print(f"{name}: {size / 1024**2:.2f} MiB")

    except sqlite3.OperationalError as exc:
        print("dbstat indisponivel:", exc)

    print("\n=== PAGINAS ===")

    page_size = conn.execute(
        "PRAGMA page_size"
    ).fetchone()[0]

    page_count = conn.execute(
        "PRAGMA page_count"
    ).fetchone()[0]

    free_pages = conn.execute(
        "PRAGMA freelist_count"
    ).fetchone()[0]

    print("Page size:", page_size)
    print("Page count:", page_count)
    print("Free pages:", free_pages)
    print("Free MiB:", free_pages * page_size / 1024**2)

finally:
    conn.close()
