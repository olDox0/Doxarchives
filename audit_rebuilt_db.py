import sqlite3
import time
from pathlib import Path

import zstandard as zstd

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data/thoth.db"
REBUILT = ROOT / "data/thoth_rebuilt.db"
DICT = ROOT / "data/thoth_dictionary.zdict"

BATCH = 500
MAX_ERRORS = 20


def connect_ro(path):
    return sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro",
        uri=True,
    )


def main():
    start = time.perf_counter()

    dictionary = zstd.ZstdCompressionDict(DICT.read_bytes())
    dec_a = zstd.ZstdDecompressor(dict_data=dictionary)
    dec_b = zstd.ZstdDecompressor(dict_data=dictionary)

    a = connect_ro(SOURCE)
    b = connect_ro(REBUILT)

    total = 0
    errors = 0
    raw_bytes = 0

    def report(kind, article_id):
        nonlocal errors
        errors += 1
        if errors <= MAX_ERRORS:
            print(f"[ERRO] {kind} | id={article_id}")

    try:
        print("=== TP5: AUDITORIA DIFERENCIAL ===")

        for label, conn in (("SOURCE", a), ("REBUILT", b)):
            integrity = conn.execute(
                "PRAGMA integrity_check"
            ).fetchall()

            print(f"{label} integrity: {integrity}")

            if integrity != [("ok",)]:
                raise RuntimeError(f"{label}: integridade inválida")

        sql = """
            SELECT id, path, title, raw_size, compressed_content
            FROM articles
            ORDER BY id
        """

        ca = a.execute(sql)
        cb = b.execute(sql)

        while True:
            rows_a = ca.fetchmany(BATCH)
            rows_b = cb.fetchmany(BATCH)

            if not rows_a and not rows_b:
                break

            if len(rows_a) != len(rows_b):
                report("Quantidade de registros", "-")

            for ra, rb in zip(rows_a, rows_b):
                article_id = ra[0]
                total += 1

                if ra[:4] != rb[:4]:
                    report("Metadados divergentes", article_id)
                    continue

                try:
                    original = dec_a.decompress(
                        ra[4], max_output_size=ra[3]
                    )
                    rebuilt = dec_b.decompress(
                        rb[4], max_output_size=rb[3]
                    )

                    raw_bytes += len(original)

                    if len(original) != ra[3]:
                        report("Raw size original", article_id)

                    if len(rebuilt) != rb[3]:
                        report("Raw size rebuilt", article_id)

                    if original != rebuilt:
                        report("Conteúdo divergente", article_id)

                except Exception as exc:
                    report(f"Descompressão: {exc}", article_id)

            if total % 5000 == 0:
                print(f"[PROGRESSO] {total:,} artigos")

        print("\n=== FTS5 ===")

        for label, conn in (("SOURCE", a), ("REBUILT", b)):
            count = conn.execute(
                "SELECT COUNT(*) FROM articles_fts"
            ).fetchone()[0]

            print(f"{label} FTS: {count}")

            if count != total:
                report("Contagem FTS", label)

        print("\n=== RESULTADO ===")
        print(f"Artigos comparados: {total}")
        print(f"Bytes descomprimidos: {raw_bytes}")
        print(f"Erros: {errors}")
        print(f"Tempo: {time.perf_counter() - start:.2f} s")

        if errors:
            print("STATUS: REPROVADO")
            return 1

        print("STATUS: APROVADO")
        return 0

    finally:
        a.close()
        b.close()


if __name__ == "__main__":
    raise SystemExit(main())