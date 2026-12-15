"""Gerador determinístico do pacote ZIP de atualização (UP-3)."""
from __future__ import annotations
import hashlib, json, os, re, subprocess, tempfile, zipfile
from pathlib import Path, PurePosixPath
from typing import Any
from .errors import E_CONFLICT, E_HASH, E_IO, E_MANIFEST, E_PATH, UpdateError
from .integrity import sha256_file
from .manifest import FORMAT, parse_manifest
from .paths import normalize_package_path, validate_unique_paths

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024
EXTERNAL_DEPENDENCIES = (
    "Doxoade/Benzaiten integration (external runtime)",
    "Microsoft Edge WebView2 Runtime",
)
ROOT_FILES = frozenset({"thoth_cli.py", "pyproject.toml", "requirements.txt", "metalcraft.toml"})
PROTECTED_DIRS = frozenset({
    "data", ".git", ".venv", "venv", ".doxoade", ".doxoade_cache", ".thoth-update",
    "__pycache__", ".cache", ".pytest_cache", "tests", "experiments", "build", "dist",
    "logs", "telemetry", "recovery_zone", "regression_tests", "pytest_temp_dir",
})
PROTECTED_SUFFIXES = (
    ".db", ".db-shm", ".db-wal", ".db-journal", ".sqlite", ".sqlite3", ".sqlite-shm",
    ".sqlite-wal", ".sqlite-journal", ".zim", ".zdict", ".ptst", ".log", ".jsonl",
    ".nxa", ".cache", ".pyc", ".exe", ".dll", ".pyd", ".so", ".dylib", ".o", ".obj",
)
SOURCE_SUFFIXES = frozenset({".py", ".pyi", ".c", ".h", ".hpp"})
FRONTEND_SUFFIXES = frozenset({".html", ".css", ".js"})
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


def _git(root: Path, *args: str) -> str:
    try:
        result = subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, encoding="utf-8")
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        raise UpdateError(E_IO, f"Falha no Git ({' '.join(args)}): {detail.strip()}") from exc
    return result.stdout.strip()


def _project_metadata(root: Path) -> tuple[str, str, tuple[str, ...]]:
    path = root / "pyproject.toml"
    if not path.is_file() or path.is_symlink():
        raise UpdateError(E_MANIFEST, "pyproject.toml ausente ou inválido.")
    try:
        try:
            import tomllib
            config = tomllib.loads(path.read_text(encoding="utf-8"))
        except ModuleNotFoundError:
            import toml
            config = toml.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise UpdateError(E_MANIFEST, f"pyproject.toml inválido: {exc}") from exc
    project = config.get("project")
    if not isinstance(project, dict) or str(project.get("name", "")).casefold() != "thotharchive":
        raise UpdateError(E_MANIFEST, "Metadados [project] não identificam thotharchive.")
    version, runtime, deps = project.get("version"), project.get("requires-python"), project.get("dependencies", [])
    if not isinstance(version, str) or not version.strip() or not isinstance(runtime, str) or not runtime.strip():
        raise UpdateError(E_MANIFEST, "project.version e project.requires-python são obrigatórios.")
    if not isinstance(deps, list) or any(not isinstance(x, str) or not x.strip() for x in deps):
        raise UpdateError(E_MANIFEST, "project.dependencies deve ser lista de strings.")
    return version, runtime, tuple(deps)


def _tracked_files(root: Path) -> list[str]:
    raw = _git(root, "ls-files", "--stage", "-z")
    result = []
    for record in raw.split("\0"):
        if not record:
            continue
        try:
            metadata, name = record.split("\t", 1)
            mode = int(metadata.split(" ", 1)[0], 8)
        except (ValueError, IndexError) as exc:
            raise UpdateError(E_IO, "Saída inesperada de git ls-files --stage.") from exc
        path = PurePosixPath(name).as_posix()
        if path.split("/", 1)[0].casefold() in {"src", "utils", "thirdparty"} or path in ROOT_FILES:
            if mode in {0o120000, 0o160000}:
                raise UpdateError(E_PATH, f"Symlink/submódulo não permitido no pacote: {path}")
            result.append(path)
    return result


def _exclusion_reason(path: str) -> str | None:
    parts = path.split("/")
    folded = [part.casefold() for part in parts]
    if any(part in PROTECTED_DIRS for part in folded):
        return "diretório protegido/operacional"
    if path.casefold().endswith(PROTECTED_SUFFIXES):
        return "extensão binária, dado ou artefato protegido"
    if "autopilot.py" in folded:
        return "script fora do pacote inicial"
    if parts[-1].casefold() == "_preview.html":
        return "pré-visualização não distribuível"
    if parts[0] not in {"src", "utils", "thirdparty"} and path not in ROOT_FILES:
        return "fora da allowlist"
    suffix = Path(path).suffix.casefold()
    if parts[0] == "src":
        allowed = FRONTEND_SUFFIXES if path.startswith("src/houses/benzaiten_gui/frontend/") else SOURCE_SUFFIXES
        if suffix not in allowed:
            return "arquivo/recurso fora dos formatos inventariados"
    elif parts[0] in {"utils", "thirdparty"} and suffix not in {".py", ".pyi"}:
        return "arquivo não-fonte fora dos formatos inventariados"
    return None


def _role(path: str) -> str:
    if path == "pyproject.toml": return "project_metadata"
    if path in {"requirements.txt", "metalcraft.toml"}: return "build_or_dependency_config"
    if path == "thoth_cli.py": return "entrypoint"
    if path.startswith("src/houses/benzaiten_gui/frontend/"): return "frontend_asset"
    suffix = Path(path).suffix.casefold()
    if suffix in {".c", ".h", ".hpp"}: return "native_source" if suffix == ".c" else "native_header"
    return "python_source"


def _collect(root: Path) -> tuple[list[dict[str, Any]], dict[str, int], list[dict[str, str]], int]:
    files, excluded, excluded_files, total = [], {}, [], 0
    for relative in _tracked_files(root):
        reason = _exclusion_reason(relative)
        if reason:
            excluded[reason] = excluded.get(reason, 0) + 1
            excluded_files.append({"path": relative, "reason": reason})
            continue
        normalized = normalize_package_path(relative)
        source = root.joinpath(*normalized.split("/"))
        if source.is_symlink() or not source.is_file():
            raise UpdateError(E_PATH, f"Arquivo ausente, não regular ou symlink: {relative}")
        size = source.stat().st_size
        if size > MAX_FILE_BYTES:
            raise UpdateError(E_IO, f"Arquivo excede 64 MiB: {relative}")
        total += size
        if total > MAX_TOTAL_BYTES:
            raise UpdateError(E_IO, "Payload excede 512 MiB.")
        files.append({"path": normalized, "size": size, "sha256": sha256_file(source), "role": _role(normalized), "_source": source})
    validate_unique_paths([item["path"] for item in files])
    missing_roots = sorted(ROOT_FILES - {item["path"] for item in files})
    if missing_roots:
        raise UpdateError(E_MANIFEST, f"Arquivos obrigatórios ausentes do pacote: {missing_roots}")
    if not files:
        raise UpdateError(E_PATH, "Nenhum arquivo elegível para o pacote.")
    files.sort(key=lambda item: item["path"].casefold())
    return files, dict(sorted(excluded.items())), excluded_files, total


def _manifest_bytes(version: str, runtime: str, deps: tuple[str, ...], commit: str, files: list[dict[str, Any]]) -> bytes:
    data = {
        "manifest_format": FORMAT, "project": "thotharchive", "project_version": version,
        "source_commit": commit, "runtime": {"python": runtime},
        "dependencies": {"python": list(deps), "external": list(EXTERNAL_DEPENDENCIES)},
        "files": [{key: item[key] for key in ("path", "size", "sha256", "role")} for item in files],
    }
    return (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _zip_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    return info


def _write_zip(path: Path, manifest: bytes, files: list[dict[str, Any]]) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.writestr(_zip_info("manifest.json"), manifest)
        for item in files:
            source, digest, size = item["_source"], hashlib.sha256(), 0
            if source.is_symlink() or not source.is_file():
                raise UpdateError(E_PATH, f"Arquivo mudou para symlink/não regular: {item['path']}")
            with source.open("rb") as reader, archive.open(_zip_info(f"payload/{item['path']}"), "w") as writer:
                while chunk := reader.read(CHUNK_SIZE):
                    digest.update(chunk); size += len(chunk); writer.write(chunk)
            if size != item["size"] or digest.hexdigest() != item["sha256"]:
                raise UpdateError(E_HASH, f"Arquivo mudou durante a geração: {item['path']}")


def _verify_zip(path: Path, files: list[dict[str, Any]]) -> None:
    try:
        with zipfile.ZipFile(path, "r") as archive:
            expected = ["manifest.json"] + [f"payload/{item['path']}" for item in files]
            if archive.namelist() != expected:
                raise UpdateError(E_MANIFEST, "Estrutura ZIP divergente do conjunto esperado.")
            manifest = parse_manifest(archive.read("manifest.json"))
            if len(manifest.files) != len(files):
                raise UpdateError(E_MANIFEST, "Quantidade de arquivos divergente no manifesto.")
            for entry, item in zip(manifest.files, files):
                if (entry.path, entry.size, entry.sha256, entry.role) != (item["path"], item["size"], item["sha256"], item["role"]):
                    raise UpdateError(E_MANIFEST, f"Manifesto divergente: {entry.path}")
                digest, size = hashlib.sha256(), 0
                with archive.open(f"payload/{entry.path}", "r") as payload:
                    while chunk := payload.read(CHUNK_SIZE):
                        digest.update(chunk); size += len(chunk)
                if size != entry.size or digest.hexdigest() != entry.sha256:
                    raise UpdateError(E_HASH, f"Hash/tamanho inválido: {entry.path}")
    except zipfile.BadZipFile as exc:
        raise UpdateError(E_MANIFEST, f"ZIP gerado inválido: {exc}") from exc


def _atomic_json(path: Path, data: dict[str, Any]) -> None:
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, sort_keys=True); stream.write("\n")
            stream.flush(); os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except Exception:
        try: os.unlink(temp_name)
        except OSError: pass
        raise


def generate_update_package(project_root: str | Path, output_path: str | Path) -> dict[str, Any]:
    """Gera ZIP v1 reproduzível e relatório JSON; saída fica fora da árvore do projeto."""
    root = Path(project_root).resolve()
    if not root.is_dir(): raise UpdateError(E_IO, f"Raiz inválida: {root}")
    output_candidate = Path(os.path.abspath(Path(output_path).expanduser()))
    try: output_candidate.relative_to(root)
    except ValueError: pass
    else: raise UpdateError(E_PATH, "ZIP/relatório devem ficar fora da árvore do projeto.")
    if output_candidate.is_symlink():
        raise UpdateError(E_PATH, "O caminho de saída não pode ser symlink.")
    output = output_candidate.resolve(strict=False)
    try: output.relative_to(root)
    except ValueError: pass
    else: raise UpdateError(E_PATH, "O destino resolvido fica dentro da árvore do projeto.")
    if output.suffix.casefold() != ".zip": raise UpdateError(E_PATH, "Saída deve terminar em .zip.")
    output.parent.mkdir(parents=True, exist_ok=True)
    if _git(root, "status", "--porcelain"):
        raise UpdateError(E_CONFLICT, "Working tree suja; gere o pacote a partir de um commit limpo.")
    commit = _git(root, "rev-parse", "HEAD").lower()
    if not _COMMIT_RE.fullmatch(commit): raise UpdateError(E_MANIFEST, "SHA Git completo inválido.")
    version, runtime, deps = _project_metadata(root)
    files, excluded, excluded_files, total = _collect(root)
    manifest_data = _manifest_bytes(version, runtime, deps, commit, files)
    fd, temp_name = tempfile.mkstemp(prefix=f".{output.name}.", suffix=".tmp", dir=output.parent)
    os.close(fd); temp_path = Path(temp_name)
    try:
        _write_zip(temp_path, manifest_data, files); _verify_zip(temp_path, files)
        archive_hash, archive_size = sha256_file(temp_path), temp_path.stat().st_size
        os.replace(temp_path, output)
    except Exception:
        try: temp_path.unlink()
        except OSError: pass
        raise
    report = {
        "report_format": "thotharchive.update-generation-report/v1", "project": "thotharchive",
        "project_version": version, "source_commit": commit, "archive": str(output),
        "archive_size": archive_size, "archive_sha256": archive_hash, "file_count": len(files),
        "payload_bytes": total, "excluded_file_count": sum(excluded.values()),
        "excluded_by_reason": excluded, "excluded_files": excluded_files,
        "files": [{k: item[k] for k in ("path", "size", "sha256", "role")} for item in files],
    }
    try: _atomic_json(output.with_suffix(".report.json"), report)
    except OSError as exc: raise UpdateError(E_IO, f"ZIP criado, mas relatório falhou: {exc}") from exc
    return report
