"""Sequential multi-ZIM indexing with per-source publication and a durable manifest."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re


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
            os.replace(partial, db)
            entry["status"] = "complete"
        except Exception as exc:
            entry["status"] = "failed"
            entry["error"] = str(exc)
            failures.append((str(path), str(exc)))
        save_manifest(manifest, data)
    return failures
