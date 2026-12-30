import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent

SOURCE = ROOT / "data/thoth.db"
REBUILT = ROOT / "data/thoth_rebuilt.db"

QUERIES = [
    "computador",
    "Brasil",
    "história",
    "ciência",
    "energia",
    "tecnologia",
    "computer",
    "chemistry",
    "computador OR ciência",
    "computador AND ciência",
    '"inteligência artificial"',
    "comput*",
]

LIMIT = 100


def connect_ro(path):
    return sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro",
        uri=True,
    )


def search(conn, query):
    return conn.execute(
        """
        SELECT rowid, bm25(articles_fts) AS score
        FROM articles_fts
        WHERE articles_fts MATCH ?
        ORDER BY score, rowid
        LIMIT ?
        """,
        (query, LIMIT),
    ).fetchall()


def main():
    start = time.perf_counter()
    a = connect_ro(SOURCE)
    b = connect_ro(REBUILT)

    errors = 0
    nonempty = 0

    try:
        print("=== TP6: AUDITORIA FTS5 ===")

        for query in QUERIES:
            t = time.perf_counter()

            original = search(a, query)
            rebuilt = search(b, query)

            elapsed = time.perf_counter() - t

            if original:
                nonempty += 1

            if original == rebuilt:
                status = "OK"
            else:
                status = "DIVERGENTE"
                errors += 1

            print(
                f"[{status}] {query!r} | "
                f"original={len(original)} "
                f"rebuilt={len(rebuilt)} | "
                f"{elapsed:.4f}s"
            )

            if status == "DIVERGENTE":
                print("  Original:", original[:5])
                print("  Rebuilt: ", rebuilt[:5])

        print("\n=== RESULTADO ===")
        print("Consultas:", len(QUERIES))
        print("Consultas com resultados:", nonempty)
        print("Divergências:", errors)
        print(
            "Tempo:",
            round(time.perf_counter() - start, 3),
            "s",
        )

        if errors or not nonempty:
            print("STATUS: REPROVADO")
            return 1

        print("STATUS: APROVADO")
        return 0

    finally:
        a.close()
        b.close()


if __name__ == "__main__":
    raise SystemExit(main())