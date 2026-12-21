import sqlite3
import time
from pathlib import Path

import zstandard as zstd


DB_PATH = Path("data/thoth.db")
DICT_PATH = Path("data/thoth_dictionary.zdict")
BATCH_SIZE = 500
REPORT_INTERVAL = 5000


def main():
    start = time.perf_counter()

    if not DB_PATH.is_file():
        raise FileNotFoundError(DB_PATH)

    if not DICT_PATH.is_file():
        raise FileNotFoundError(DICT_PATH)

    dictionary = zstd.ZstdCompressionDict(
        DICT_PATH.read_bytes()
    )

    decompressor = zstd.ZstdDecompressor(
        dict_data=dictionary
    )

    uri = DB_PATH.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)

    try:
        conn.execute("PRAGMA query_only = ON")

        print("=== INTEGRIDADE SQLITE ===")

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        print(integrity)

        total = conn.execute(
            "SELECT COUNT(*) FROM articles"
        ).fetchone()[0]

        print(f"\nTotal de artigos: {total}")

        print("\n=== AUDITORIA ZSTD ===")

        cursor = conn.execute("""
            SELECT id, compressed_content, raw_size
            FROM articles
            ORDER BY id
        """)

        ok = 0
        errors = 0
        size_mismatch = 0
        utf8_errors = 0
        previous_id = None
        gaps = 0
        checked = 0
        raw_total = 0
        compressed_total = 0
        examples = []

        while True:
            rows = cursor.fetchmany(BATCH_SIZE)

            if not rows:
                break

            for article_id, blob, raw_size in rows:
                checked += 1

                if previous_id is not None:
                    if article_id != previous_id + 1:
                        gaps += 1

                previous_id = article_id

                try:
                    data = decompressor.decompress(blob)
                    compressed_total += len(blob)
                    raw_total += len(data)

                    if len(data) != raw_size:
                        size_mismatch += 1

                        if len(examples) < 20:
                            examples.append(
                                f"ID {article_id}: "
                                f"size {len(data)} != {raw_size}"
                            )

                        continue

                    try:
                        data.decode("utf-8", errors="strict")
                    except UnicodeDecodeError as exc:
                        utf8_errors += 1

                        if len(examples) < 20:
                            examples.append(
                                f"ID {article_id}: UTF8 {exc}"
                            )

                        continue

                    ok += 1

                except Exception as exc:
                    errors += 1

                    if len(examples) < 20:
                        examples.append(
                            f"ID {article_id}: {exc}"
                        )

            if checked % REPORT_INTERVAL == 0:
                elapsed = time.perf_counter() - start

                print(
                    f"{checked}/{total} | "
                    f"OK={ok} | "
                    f"ERROS={errors} | "
                    f"{elapsed:.1f}s",
                    flush=True,
                )

        print("\n=== RESULTADO FINAL ===")
        print(f"Verificados: {checked}")
        print(f"OK: {ok}")
        print(f"Erros Zstd: {errors}")
        print(f"Size mismatch: {size_mismatch}")
        print(f"Erros UTF-8: {utf8_errors}")
        print(f"Quebras na sequencia de IDs: {gaps}")

        print("\n=== VOLUME ===")
        print(f"Raw bytes: {raw_total}")
        print(f"Compressed bytes: {compressed_total}")

        if raw_total:
            ratio = compressed_total / raw_total * 100
            print(f"Ratio: {ratio:.2f}%")

        print("\n=== TABELAS FTS ===")

        tables = conn.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND sql LIKE '%USING fts5%'
        """).fetchall()

        for (name,) in tables:
            quoted = '"' + name.replace('"', '""') + '"'

            try:
                count = conn.execute(
                    f"SELECT COUNT(*) FROM {quoted}"
                ).fetchone()[0]

                print(f"{name}: {count}")

            except sqlite3.Error as exc:
                print(f"{name}: ERRO {exc}")

        if examples:
            print("\n=== PRIMEIROS PROBLEMAS ===")

            for example in examples:
                print(example)

        elapsed = time.perf_counter() - start
        print(f"\nTempo total: {elapsed:.2f}s")

    finally:
        conn.close()


if __name__ == "__main__":
    main()