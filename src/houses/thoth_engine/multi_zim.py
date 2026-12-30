"""Sequential multi-ZIM indexing with per-source publication and a durable manifest."""
import asyncio
import hashlib
import sqlite3
import json
import os
from pathlib import Path
import re

def validate_database(db_path):
    """Valida integridade SQLite e correspondência entre articles e FTS5."""
    db_path = Path(db_path)

    if not db_path.is_file():
        raise RuntimeError(f"Banco não encontrado: {db_path}")

    if db_path.stat().st_size == 0:
        raise RuntimeError(f"Banco vazio: {db_path}")

    conn = sqlite3.connect(str(db_path))

    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()

        if not integrity or integrity[0] != "ok":
            detail = integrity[0] if integrity else "sem resultado"
            raise RuntimeError(f"SQLite integrity_check falhou: {detail}")

        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
            )
        }

        required = {"articles", "articles_fts"}
        missing = required - tables

        if missing:
            raise RuntimeError(
                f"Tabelas obrigatórias ausentes: {', '.join(sorted(missing))}"
            )

        article_count = conn.execute(
            "SELECT COUNT(*) FROM articles"
        ).fetchone()[0]

        fts_count = conn.execute(
            "SELECT COUNT(*) FROM articles_fts"
        ).fetchone()[0]

        missing_fts = conn.execute("""
            SELECT COUNT(*)
            FROM articles AS a
            LEFT JOIN articles_fts AS f ON f.rowid = a.id
            WHERE f.rowid IS NULL
        """).fetchone()[0]

        orphan_fts = conn.execute("""
            SELECT COUNT(*)
            FROM articles_fts AS f
            LEFT JOIN articles AS a ON a.id = f.rowid
            WHERE a.id IS NULL
        """).fetchone()[0]

        if article_count != fts_count or missing_fts or orphan_fts:
            raise RuntimeError(
                "Divergência articles/FTS5: "
                f"articles={article_count}, fts={fts_count}, "
                f"sem_fts={missing_fts}, fts_sem_article={orphan_fts}"
            )

        conn.execute(
            "INSERT INTO articles_fts(articles_fts) VALUES('integrity-check')"
        )
        conn.commit()

        return {
            "integrity": "ok",
            "articles": article_count,
            "fts_entries": fts_count,
            "empty": article_count == 0,
        }

    except sqlite3.Error as exc:
        raise RuntimeError(f"Falha na validação SQLite/FTS5: {exc}") from exc

    finally:
        conn.close()

def identity(path):
    path = Path(path).resolve()
    stat = path.stat()
    return {"path": str(path), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def save_manifest(path, data):
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def source_key(path):
    path = Path(path).resolve()
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", path.stem)[:60] or "zim"
    digest = hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:12]
    return f"{slug}-{digest}"


def run_many(paths, output, batch=2000, dictionaries=None, pipeline_factory=None):
    """Build one DB per source. Completed sources are skipped only if unchanged.

    Interrupted sources are rebuilt from the beginning; partial DBs are retained
    for inspection and never treated as completed.
    """
    if batch < 1:
        raise ValueError("batch deve ser >= 1")
    paths = [Path(p).resolve() for p in paths]
    if not paths or len(set(paths)) != len(paths):
        raise ValueError("Informe ZIMs distintos")
    dictionaries = list(dictionaries or [None] * len(paths))
    if len(dictionaries) != len(paths):
        raise ValueError("Informe um dicionário por ZIM")
    out = Path(output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / "manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {"version": 1, "sources": {}}
    if data.get("version") != 1:
        raise ValueError("Versão de manifesto incompatível")
    if pipeline_factory is None:
        from .strap_pipeline import StrapPipeline
        pipeline_factory = StrapPipeline
    failures = []
    for path, dictionary in zip(paths, dictionaries):
        key = source_key(path)
        info = identity(path)
        if dictionary:
            dictionary = Path(dictionary).resolve()
            info["dictionary"] = identity(dictionary)
        else:
            info["dictionary"] = None
        info["batch"] = batch
        db = out / (key + ".db")
        partial = out / (key + ".partial.db")
        old = data["sources"].get(key)
        if old and old["status"] == "complete":
            if old["identity"] != info or not db.is_file():
                raise ValueError(f"Fonte alterada ou banco ausente: {path}; use outra saída")
            continue
        if db.exists() or partial.exists():
            raise ValueError(f"Saída existente: {db} ou {partial}; inspecione e mova antes de repetir")
        entry = {"identity": info, "db": str(db), "status": "running"}
        data["sources"][key] = entry
        save_manifest(manifest, data)
        try:
            pipeline = pipeline_factory(str(path), str(partial), use_kiwix=False,
                                        dict_path=str(dictionary) if dictionary else None,
                                        batch_size=batch)
            asyncio.run(pipeline.run())

            if not partial.is_file():
                raise RuntimeError("Pipeline não produziu banco")

            validation = validate_database(partial)

            os.replace(partial, db)

            entry["validation"] = validation
            entry["status"] = "complete"
        except Exception as exc:
            entry["status"] = "failed"
            entry["error"] = str(exc)
            failures.append((str(path), str(exc)))
        save_manifest(manifest, data)
    return failures
