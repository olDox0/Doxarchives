"""Validador e aplicador controlado de pacotes ZIP v1 (UP-4).

O módulo faz preflight integral, persiste o plano de arquivos e aplica cada
destino atomicamente sob lock exclusivo. O rollback está em recovery.py.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import re
import stat
import sys
import tempfile
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import (
    E_COMPATIBILITY, E_CONFLICT, E_DEPENDENCY, E_HASH, E_IO, E_MANIFEST,
    E_PATH, E_PROTECTED, UpdateError,
)
from .file_ops import atomic_write_bytes
from .integrity import sha256_file
from .journal import OperationLock, TransactionJournal
from .manifest import ManifestFile, UpdateManifest, parse_manifest
from .paths import resolve_package_target

MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED = 512 * 1024 * 1024
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_ENTRIES = 10001  # manifest + até 10.000 payloads
MAX_EXPANSION_RATIO = 200
_ALLOWED_COMPRESSION = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}


@dataclass(frozen=True)
class _PlannedFile:
    entry: ManifestFile
    zip_name: str
    target: Path
    existing_sha256: str | None
    action: str  # create, replace, unchanged


@dataclass(frozen=True)
class _UpdatePlan:
    archive: Path
    archive_sha256: str
    root: Path
    manifest: UpdateManifest
    files: tuple[_PlannedFile, ...]
    current_version: str | None


def _version_tuple(value: str) -> tuple[int, ...]:
    if not isinstance(value, str) or not re.fullmatch(r"\d+(?:\.\d+)*", value):
        raise ValueError(f"versão não suportada pelo verificador mínimo: {value!r}")
    parts = [int(part) for part in value.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _compare_versions(left: tuple[int, ...], right: tuple[int, ...]) -> int:
    """Compara versões numéricas tratando zeros finais como equivalentes."""
    width = max(len(left), len(right))
    a = left + (0,) * (width - len(left))
    b = right + (0,) * (width - len(right))
    return (a > b) - (a < b)


def _satisfies_version(version: str, specification: str) -> bool:
    current = _version_tuple(version)
    current_parts = tuple(int(part) for part in version.split("."))
    if not specification:
        return True
    for clause in specification.split(","):
        clause = clause.strip()
        match = re.fullmatch(r"(~=|==|!=|>=|<=|>|<)\s*(\d+(?:\.\d+)*)(?:\.\*)?", clause)
        if not match:
            raise ValueError(f"restrição de versão não suportada: {clause!r}")
        operator, required_text = match.group(1), match.group(2)
        required = _version_tuple(required_text)
        required_parts = tuple(int(part) for part in required_text.split("."))
        wildcard = clause.endswith(".*")
        if wildcard and operator not in {"==", "!="}:
            raise ValueError(f"wildcard inválido: {clause!r}")
        if wildcard:
            equal = current_parts[:len(required_parts)] == required_parts
            passed = equal if operator == "==" else not equal
        elif operator == "==":
            passed = _compare_versions(current, required) == 0
        elif operator == "!=":
            passed = _compare_versions(current, required) != 0
        elif operator == ">=":
            passed = _compare_versions(current, required) >= 0
        elif operator == "<=":
            passed = _compare_versions(current, required) <= 0
        elif operator == ">":
            passed = _compare_versions(current, required) > 0
        elif operator == "<":
            passed = _compare_versions(current, required) < 0
        else:
            upper = required_parts[:-2] + (required_parts[-2] + 1,) if len(required_parts) > 1 else (required_parts[0] + 1,)
            passed = _compare_versions(current, required) >= 0 and _compare_versions(current, upper) < 0
        if not passed:
            return False
    return True


def _split_requirement(raw: str) -> tuple[str, str]:
    match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[A-Za-z0-9_,.-]+\])?(.*)", raw.strip())
    if not match:
        raise ValueError(f"dependência não suportada: {raw!r}")
    name, tail = match.group(1), match.group(2).strip()
    if tail and not re.fullmatch(r"(?:~=|==|!=|>=|<=|>|<)\s*\d+(?:\.\d+)*(?:\.\*)?(?:\s*,\s*(?:~=|==|!=|>=|<=|>|<)\s*\d+(?:\.\d+)*(?:\.\*)?)*", tail):
        raise ValueError(f"marcadores ou restrições não suportados: {tail!r}")
    return name, tail


def _read_project_version(root: Path) -> str | None:
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return None
    try:
        try:
            import tomllib
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        except ModuleNotFoundError:
            import toml
            data = toml.loads(pyproject.read_text(encoding="utf-8"))
        project = data.get("project", {})
        if project.get("name", "").casefold().replace("_", "-") != "thotharchive":
            raise UpdateError(E_COMPATIBILITY, "O diretório de destino não contém um projeto Thotharchive.")
        version = project.get("version")
        if not isinstance(version, str) or not version:
            raise UpdateError(E_COMPATIBILITY, "Versão local ausente em pyproject.toml.")
        return version
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(E_COMPATIBILITY, f"Não foi possível ler pyproject.toml local: {exc}") from exc


def _check_runtime_and_version(manifest: UpdateManifest, root: Path) -> str | None:
    try:
        if not _satisfies_version(".".join(map(str, sys.version_info[:3])), manifest.runtime_python):
            raise UpdateError(
                E_COMPATIBILITY,
                f"Python incompatível: atual {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}, requerido {manifest.runtime_python}.",
            )
        package_version = _version_tuple(manifest.project_version)
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(E_MANIFEST, f"Especificação de versão inválida: {exc}") from exc

    current_version = _read_project_version(root)
    if current_version is not None:
        try:
            if _compare_versions(package_version, _version_tuple(current_version)) < 0:
                raise UpdateError(
                    E_COMPATIBILITY,
                    f"Downgrade recusado: instalado {current_version}, pacote {manifest.project_version}.",
                )
        except UpdateError:
            raise
        except Exception as exc:
            raise UpdateError(E_COMPATIBILITY, f"Versão local inválida: {exc}") from exc

    for raw_requirement in manifest.python_dependencies:
        try:
            name, specification = _split_requirement(raw_requirement)
            installed = importlib.metadata.version(name)
            if not _satisfies_version(installed, specification):
                raise UpdateError(
                    E_DEPENDENCY,
                    f"Dependência incompatível: {name} {installed}; requerido {specification}.",
                )
        except importlib.metadata.PackageNotFoundError as exc:
            raise UpdateError(E_DEPENDENCY, f"Dependência Python ausente: {raw_requirement}.") from exc
        except UpdateError:
            raise
        except Exception as exc:
            raise UpdateError(E_DEPENDENCY, f"Não foi possível verificar '{raw_requirement}': {exc}") from exc
    return current_version



def _check_case_collisions(root: Path, relative: str) -> None:
    current = root
    for part in relative.split("/"):
        if not current.is_dir():
            return
        try:
            matches = [item.name for item in current.iterdir() if item.name.casefold() == part.casefold()]
        except OSError as exc:
            raise UpdateError(E_IO, f"Falha ao inspecionar diretório {current}: {exc}") from exc
        if matches and part not in matches:
            raise UpdateError(E_CONFLICT, f"Colisão de caixa no destino: {relative} (componente existente: {matches[0]}).")
        if matches:
            current = current / matches[0]
        else:
            return


def _read_manifest(archive: zipfile.ZipFile) -> UpdateManifest:
    try:
        info = archive.getinfo("manifest.json")
    except KeyError as exc:
        raise UpdateError(E_MANIFEST, "manifest.json ausente.") from exc
    if info.file_size > MAX_MANIFEST_BYTES:
        raise UpdateError(E_MANIFEST, "manifest.json excede 2 MiB.")
    if info.flag_bits & 0x1:
        raise UpdateError(E_MANIFEST, "Manifesto criptografado não é permitido.")
    try:
        return parse_manifest(archive.read(info))
    except UpdateError:
        raise
    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
        raise UpdateError(E_MANIFEST, f"Não foi possível ler manifest.json: {exc}") from exc


def _preflight(package_path: str | Path, project_root: str | Path, *, replace_existing: bool) -> _UpdatePlan:
    archive_path = Path(package_path).expanduser().absolute()
    root = Path(project_root).resolve()
    if not root.is_dir():
        raise UpdateError(E_IO, f"Diretório de destino inválido: {root}")
    if archive_path.is_symlink() or not archive_path.is_file():
        raise UpdateError(E_PATH, "Pacote deve ser um arquivo regular, não symlink.")
    try:
        archive_path = archive_path.resolve(strict=True)
        archive_size = archive_path.stat().st_size
        if archive_size <= 0 or archive_size > MAX_ARCHIVE_BYTES:
            raise UpdateError(E_MANIFEST, f"Tamanho do ZIP fora do limite: {archive_size} bytes.")
        archive_digest = sha256_file(archive_path)
        with zipfile.ZipFile(archive_path, "r") as archive:
            infos = archive.infolist()
            if len(infos) < 2 or len(infos) > MAX_ENTRIES:
                raise UpdateError(E_MANIFEST, f"Quantidade de entradas ZIP inválida: {len(infos)}.")
            names = [item.filename for item in infos]
            if len(set(names)) != len(names):
                raise UpdateError(E_MANIFEST, "ZIP contém nomes de entrada duplicados.")
            if names[0] != "manifest.json":
                raise UpdateError(E_MANIFEST, "manifest.json deve ser a primeira entrada.")
            if any(item.is_dir() for item in infos):
                raise UpdateError(E_MANIFEST, "Entradas de diretório explícitas não são permitidas.")
            for info in infos:
                if info.flag_bits & 0x1:
                    raise UpdateError(E_MANIFEST, f"Entrada criptografada não permitida: {info.filename}")
                if info.compress_type not in _ALLOWED_COMPRESSION:
                    raise UpdateError(E_MANIFEST, f"Método de compressão não permitido: {info.filename}")
                mode = (info.external_attr >> 16) & 0xFFFF
                if stat.S_ISLNK(mode):
                    raise UpdateError(E_PATH, f"Symlink dentro do ZIP: {info.filename}")
                if info.file_size < 0 or info.compress_size < 0:
                    raise UpdateError(E_MANIFEST, f"Tamanho ZIP inválido: {info.filename}")
                if info.file_size > MAX_FILE_BYTES and info.filename != "manifest.json":
                    raise UpdateError(E_MANIFEST, f"Entrada excede 64 MiB: {info.filename}")
                if info.file_size and (not info.compress_size or info.file_size / info.compress_size > MAX_EXPANSION_RATIO):
                    raise UpdateError(E_MANIFEST, f"Taxa de expansão excessiva: {info.filename}")
            manifest = _read_manifest(archive)
            expected_names = {"manifest.json"} | {f"payload/{item.path}" for item in manifest.files}
            if set(names) != expected_names:
                missing = sorted(expected_names - set(names))
                extra = sorted(set(names) - expected_names)
                raise UpdateError(E_MANIFEST, "Entradas ZIP não correspondem ao manifesto.", details={"missing": missing, "extra": extra})

            total_uncompressed = sum(item.file_size for item in infos)
            if total_uncompressed > MAX_TOTAL_UNCOMPRESSED:
                raise UpdateError(E_MANIFEST, "Expansão total do ZIP excede 512 MiB.")

            planned: list[_PlannedFile] = []
            for entry in manifest.files:
                info = archive.getinfo(f"payload/{entry.path}")
                if info.file_size != entry.size:
                    raise UpdateError(E_HASH, f"Tamanho divergente no ZIP: {entry.path}.")
                digest = hashlib.sha256()
                actual_size = 0
                try:
                    with archive.open(info, "r") as stream:
                        while True:
                            chunk = stream.read(1024 * 1024)
                            if not chunk:
                                break
                            actual_size += len(chunk)
                            if actual_size > entry.size:
                                raise UpdateError(E_HASH, f"Conteúdo excede tamanho do manifesto: {entry.path}.")
                            digest.update(chunk)
                except UpdateError:
                    raise
                except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
                    raise UpdateError(E_MANIFEST, f"Falha ao descomprimir {entry.path}: {exc}") from exc
                if actual_size != entry.size or digest.hexdigest() != entry.sha256:
                    raise UpdateError(E_HASH, f"Tamanho/hash divergente: {entry.path}.")

                target = resolve_package_target(root, entry.path)
                _check_case_collisions(root, entry.path)
                if target.exists():
                    if target.is_symlink() or not target.is_file():
                        raise UpdateError(E_PROTECTED, f"Destino existente não é arquivo regular: {entry.path}.")
                    existing_hash = sha256_file(target)
                    if existing_hash == entry.sha256:
                        action = "unchanged"
                    elif not replace_existing:
                        raise UpdateError(E_CONFLICT, f"Arquivo existente difere do pacote: {entry.path}. Use replace_existing=True após revisar o conflito.")
                    else:
                        action = "replace"
                else:
                    existing_hash = None
                    action = "create"
                planned.append(_PlannedFile(entry, f"payload/{entry.path}", target, existing_hash, action))

        current_version = _check_runtime_and_version(manifest, root)
        return _UpdatePlan(archive_path, archive_digest, root, manifest, tuple(planned), current_version)
    except UpdateError:
        raise
    except zipfile.BadZipFile as exc:
        raise UpdateError(E_MANIFEST, f"ZIP inválido: {exc}") from exc
    except (OSError, EOFError, zipfile.LargeZipFile) as exc:
        raise UpdateError(E_IO, f"Falha ao inspecionar pacote: {exc}") from exc


def _plan_report(plan: _UpdatePlan) -> dict[str, Any]:
    return {
        "valid": True,
        "project": plan.manifest.project,
        "package_version": plan.manifest.project_version,
        "current_version": plan.current_version,
        "source_commit": plan.manifest.source_commit,
        "archive_sha256": plan.archive_sha256,
        "file_count": len(plan.files),
        "create_count": sum(item.action == "create" for item in plan.files),
        "replace_count": sum(item.action == "replace" for item in plan.files),
        "unchanged_count": sum(item.action == "unchanged" for item in plan.files),
        "files": [
            {
                "path": item.entry.path,
                "action": item.action,
                "size": item.entry.size,
                "sha256": item.entry.sha256,
                "existing_sha256": item.existing_sha256,
            }
            for item in plan.files
        ],
        "external_dependencies": list(plan.manifest.external_dependencies),
        "dependencies_checked": list(plan.manifest.python_dependencies),
    }


def validate_update_package(
    package_path: str | Path,
    project_root: str | Path,
    *,
    replace_existing: bool = False,
) -> dict[str, Any]:
    """Valida ZIP, manifesto, conteúdo, runtime, dependências e destinos sem alterar o projeto.

    Por padrão, arquivos existentes com conteúdo diferente são conflitos. A
    substituição exige autorização explícita via replace_existing=True.
    """
    return _plan_report(_preflight(package_path, project_root, replace_existing=replace_existing))


def _save_backup(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise UpdateError(E_PROTECTED, f"Symlink no destino de backup: {path}")
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except OSError as exc:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise UpdateError(E_IO, f"Falha ao preservar backup {path}: {exc}") from exc


def _apply_update_package_locked(
    package_path: str | Path,
    project_root: str | Path,
    *,
    replace_existing: bool = False,
    expected_validation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Implementação interna; o lock da instalação é mantido pelo wrapper."""
    plan = _preflight(package_path, project_root, replace_existing=replace_existing)
    current_validation = _plan_report(plan)
    if expected_validation is not None and current_validation != expected_validation:
        raise UpdateError(
            E_CONFLICT,
            "O pacote ou o plano de arquivos mudou após a confirmação; aplicação cancelada. Valide novamente.",
        )
    if sha256_file(plan.archive) != plan.archive_sha256:
        raise UpdateError(E_HASH, "O pacote mudou após a validação.")

    transaction_id = uuid.uuid4().hex
    journal = TransactionJournal.create(plan.root, transaction_id)
    file_records = []
    for item in plan.files:
        file_records.append({
            "path": item.entry.path,
            "action": item.action,
            "old_sha256": item.existing_sha256,
            "new_sha256": item.entry.sha256,
            "backup": f"backup/{item.entry.path}" if item.action == "replace" else None,
            "status": "unchanged" if item.action == "unchanged" else "planned",
        })
    file_plan_identity = [
        {key: record.get(key) for key in ("path", "action", "old_sha256", "new_sha256", "backup")}
        for record in file_records
    ]
    file_plan_bytes = json.dumps(
        file_plan_identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    journal.data["metadata"] = {
        "project": plan.manifest.project,
        "previous_version": plan.current_version,
        "applied_version": plan.manifest.project_version,
        "source_commit": plan.manifest.source_commit,
        "archive_sha256": plan.archive_sha256,
        "file_plan_complete": True,
        "file_plan_count": len(file_records),
        "file_plan_sha256": hashlib.sha256(file_plan_bytes).hexdigest(),
        "files": file_records,
    }
    journal._save()
    journal.transition("VALIDATED", detail="Preflight integral e plano completo de arquivos persistidos.")
    journal.transition("APPLYING", detail="Início da aplicação por arquivo.")

    backup_root = journal.directory / "backup"
    try:
        with zipfile.ZipFile(plan.archive, "r") as archive:
            for index, item in enumerate(plan.files):
                record = journal.data["metadata"]["files"][index]
                if item.action == "unchanged":
                    continue

                payload = archive.read(item.zip_name)
                if len(payload) != item.entry.size or hashlib.sha256(payload).hexdigest() != item.entry.sha256:
                    raise UpdateError(E_HASH, f"Conteúdo mudou durante a aplicação: {item.entry.path}.")

                if item.action == "replace":
                    if item.existing_sha256 is None or not item.target.is_file() or sha256_file(item.target) != item.existing_sha256:
                        raise UpdateError(E_CONFLICT, f"Arquivo mudou após preflight: {item.entry.path}.")
                    backup_path = backup_root.joinpath(*item.entry.path.split("/"))
                    _save_backup(backup_path, item.target.read_bytes())
                    if sha256_file(backup_path) != item.existing_sha256:
                        raise UpdateError(E_HASH, f"Backup não confere: {item.entry.path}.")
                record["status"] = "prepared"
                journal._save()

                atomic_write_bytes(
                    plan.root,
                    item.entry.path,
                    payload,
                    expected_existing_sha256=item.existing_sha256 if item.action == "replace" else None,
                )
                record["status"] = "applied"
                journal._save()

        journal.transition("APPLIED", detail="Todos os arquivos foram aplicados e registrados.")
    except Exception as exc:
        try:
            journal.transition("RECOVERY_REQUIRED", detail=f"Aplicação interrompida: {type(exc).__name__}: {exc}")
        except UpdateError:
            pass
        if isinstance(exc, UpdateError):
            raise
        raise UpdateError(E_IO, f"Aplicação interrompida; transação {transaction_id} requer recuperação: {exc}") from exc

    report = _plan_report(plan)
    report.update({
        "applied": True,
        "transaction_id": transaction_id,
        "journal": str(journal.path),
        "backup_directory": str(backup_root),
        "state": journal.state,
    })
    return report



def apply_update_package(
    package_path: str | Path,
    project_root: str | Path,
    *,
    replace_existing: bool = False,
    expected_validation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aplica pacote sob lock exclusivo e persiste o plano antes das escritas.

    Quando expected_validation é fornecido, o plano é recalculado sob lock e
    precisa corresponder integralmente ao preflight confirmado pelo chamador.
    """
    root = Path(project_root).resolve()
    with OperationLock(root, "apply"):
        return _apply_update_package_locked(
            package_path,
            root,
            replace_existing=replace_existing,
            expected_validation=expected_validation,
        )
