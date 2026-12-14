"""Leitura estrita do manifesto thotharchive.update/v1."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from .errors import E_MANIFEST, UpdateError
from .paths import validate_unique_paths

FORMAT = "thotharchive.update/v1"
_PROJECT = "thotharchive"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_COMMIT = re.compile(r"^[0-9a-f]{7,40}$")


@dataclass(frozen=True)
class ManifestFile:
    path: str
    size: int
    sha256: str
    role: str


@dataclass(frozen=True)
class UpdateManifest:
    manifest_format: str
    project: str
    project_version: str
    source_commit: str
    runtime_python: str
    python_dependencies: tuple[str, ...]
    external_dependencies: tuple[str, ...]
    files: tuple[ManifestFile, ...]


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise UpdateError(E_MANIFEST, f"Chave JSON duplicada: {key!r}")
        result[key] = value
    return result


def _require_keys(value: dict, expected: set[str], label: str) -> None:
    missing = expected - value.keys()
    extra = value.keys() - expected
    if missing or extra:
        raise UpdateError(
            E_MANIFEST,
            f"Campos inválidos em {label}.",
            details={"missing": sorted(missing), "extra": sorted(extra)},
        )


def parse_manifest(source: str | bytes) -> UpdateManifest:
    """Decodifica e valida o contrato estrutural do manifesto, sem tocar no disco."""
    try:
        raw = json.loads(source, object_pairs_hook=_unique_object)
    except UpdateError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
        raise UpdateError(E_MANIFEST, f"JSON inválido: {exc}") from exc

    if not isinstance(raw, dict):
        raise UpdateError(E_MANIFEST, "A raiz do manifesto deve ser um objeto JSON.")
    _require_keys(
        raw,
        {"manifest_format", "project", "project_version", "source_commit", "runtime", "dependencies", "files"},
        "manifest",
    )
    if raw["manifest_format"] != FORMAT or raw["project"] != _PROJECT:
        raise UpdateError(E_MANIFEST, "Formato ou identificador de projeto não suportado.")
    if not isinstance(raw["project_version"], str) or not raw["project_version"].strip():
        raise UpdateError(E_MANIFEST, "project_version deve ser texto não vazio.")
    if not isinstance(raw["source_commit"], str) or not _COMMIT.fullmatch(raw["source_commit"]):
        raise UpdateError(E_MANIFEST, "source_commit deve ser um SHA Git hexadecimal (7–40 caracteres).")

    runtime = raw["runtime"]
    deps = raw["dependencies"]
    if not isinstance(runtime, dict) or set(runtime) != {"python"}:
        raise UpdateError(E_MANIFEST, "runtime deve conter somente o campo python.")
    if not isinstance(runtime["python"], str) or not runtime["python"].strip():
        raise UpdateError(E_MANIFEST, "runtime.python deve ser uma especificação não vazia.")
    if not isinstance(deps, dict) or set(deps) != {"python", "external"}:
        raise UpdateError(E_MANIFEST, "dependencies deve conter python e external.")

    def dependency_list(value: Any, label: str) -> tuple[str, ...]:
        if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
            raise UpdateError(E_MANIFEST, f"dependencies.{label} deve ser uma lista de textos não vazios.")
        if len({x.casefold() for x in value}) != len(value):
            raise UpdateError(E_MANIFEST, f"Dependência duplicada em dependencies.{label}.")
        return tuple(value)

    if not isinstance(raw["files"], list) or not raw["files"]:
        raise UpdateError(E_MANIFEST, "files deve ser uma lista não vazia.")
    files: list[ManifestFile] = []
    for index, item in enumerate(raw["files"]):
        label = f"files[{index}]"
        if not isinstance(item, dict):
            raise UpdateError(E_MANIFEST, f"{label} deve ser um objeto.")
        _require_keys(item, {"path", "size", "sha256", "role"}, label)
        if not isinstance(item["path"], str):
            raise UpdateError(E_MANIFEST, f"{label}.path deve ser texto.")
        if isinstance(item["size"], bool) or not isinstance(item["size"], int) or item["size"] < 0:
            raise UpdateError(E_MANIFEST, f"{label}.size deve ser inteiro não negativo.")
        if not isinstance(item["sha256"], str) or not _SHA256.fullmatch(item["sha256"]):
            raise UpdateError(E_MANIFEST, f"{label}.sha256 deve conter 64 caracteres hexadecimais minúsculos.")
        if not isinstance(item["role"], str) or not item["role"].strip():
            raise UpdateError(E_MANIFEST, f"{label}.role deve ser texto não vazio.")
        files.append(ManifestFile(item["path"], item["size"], item["sha256"], item["role"]))

    normalized = validate_unique_paths([entry.path for entry in files])
    files = [ManifestFile(path, entry.size, entry.sha256, entry.role) for path, entry in zip(normalized, files)]
    return UpdateManifest(
        manifest_format=FORMAT,
        project=_PROJECT,
        project_version=raw["project_version"],
        source_commit=raw["source_commit"],
        runtime_python=runtime["python"],
        python_dependencies=dependency_list(deps["python"], "python"),
        external_dependencies=dependency_list(deps["external"], "external"),
        files=tuple(files),
    )
