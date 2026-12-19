"""Read-only diagnostics and focused self-tests for federated Hades search.

Examples:
    python scripts/diagnose_federated_search.py --self-test
    python scripts/diagnose_federated_search.py --db data/thoth.db --query Python
    python scripts/diagnose_federated_search.py --self-test --db data/thoth.db
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SELF_TESTS = (
    "tests/test_federated_search.py",
    "tests/test_federated_sqlite_integration.py",
    "tests/test_federated_engine_controls.py",
    "tests/test_federated_identity_collisions.py",
    "tests/test_federated_adapter_lifecycle.py",
    "tests/test_federated_diagnostics.py",
    "tests/test_federated_gui_bridge.py",
    "tests/test_federated_gui_integration.py",
    "tests/test_federated_cli.py",
    "tests/test_gui_multidb_regression.py",
    "tests/test_zim_reader_directory.py",
)


def inspect_hades(db_path: Path, query: str, limit: int) -> dict:
    """Inspect one Hades database through a SQLite read-only connection."""
    started = time.perf_counter()
    report = {
        "path": str(db_path),
        "exists": db_path.is_file(),
        "size_bytes": db_path.stat().st_size if db_path.is_file() else None,
        "integrity": None,
        "schema_ok": False,
        "fts_query_ok": False,
        "matches": None,
        "error": None,
    }
    if not report["exists"]:
        report["error"] = "Arquivo não encontrado; nenhuma conexão foi aberta."
        report["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)
        return report

    try:
        uri = db_path.resolve().as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True) as conn:
            integrity = conn.execute("PRAGMA quick_check").fetchone()
            report["integrity"] = integrity[0] if integrity else "sem resposta"
            conn.execute("SELECT 1 FROM articles_fts LIMIT 0")
            conn.execute(
                "SELECT id, path, title, compressed_content, raw_size "
                "FROM articles LIMIT 0"
            )
            report["schema_ok"] = True

            from src.houses.thoth_engine.searcher import _fts_safe

            match_query = _fts_safe(query)
            if match_query:
                rows = conn.execute(
                    "SELECT a.id FROM articles_fts f "
                    "JOIN articles a ON a.id = f.rowid "
                    "WHERE articles_fts MATCH ? LIMIT ?",
                    (match_query, limit),
                ).fetchall()
                report["matches"] = len(rows)
            else:
                report["matches"] = 0
            report["fts_query_ok"] = True
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"

    report["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)
    return report


def run_self_tests() -> int:
    command = [sys.executable, "-m", "pytest", "-q", *SELF_TESTS]
    print("Executando autotestes federados e regressão GUI:")
    print(" ".join(command))
    return subprocess.run(command, cwd=REPO_ROOT).returncode


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--db", action="append", type=Path, default=[])
    parser.add_argument("--query", default="Python")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()

    if not args.self_test and not args.db:
        parser.error("informe --self-test, --db ou ambos")
    if args.limit < 1:
        parser.error("--limit deve ser maior que zero")
    return args


def main() -> int:
    args = parse_args()
    exit_code = 0

    if args.self_test:
        exit_code = run_self_tests()

    reports = []
    for db_path in args.db:
        report = inspect_hades(db_path, args.query, args.limit)
        reports.append(report)
        status = (
            report["exists"]
            and report["integrity"] == "ok"
            and report["schema_ok"]
            and report["fts_query_ok"]
        )
        print(
            f"[{'OK' if status else 'FALHA'}] {report['path']} | "
            f"integridade={report['integrity']} | "
            f"schema={report['schema_ok']} | "
            f"FTS={report['fts_query_ok']} | "
            f"resultados={report['matches']} | "
            f"{report['elapsed_ms']} ms"
        )
        if report["error"]:
            print(f"  Diagnóstico: {report['error']}")
        if not status:
            exit_code = 1

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(
                {"query": args.query, "limit": args.limit, "sources": reports},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"Relatório JSON: {args.json_out}")

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
