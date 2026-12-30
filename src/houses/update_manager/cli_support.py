"""Resolução segura da raiz e leitura da metadata oficial do Thotharchive."""

from __future__ import annotations

import re
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Any

from .errors import E_COMPATIBILITY, UpdateError

_PROJECT_NAME = "thotharchive"
_NUMERIC_VERSION = re.compile(r"\d+(?:\.\d+)*\Z")


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        try:
            import tomllib
        except ModuleNotFoundError:  # Python 3.10
            import toml
            data = toml.loads(path.read_text(encoding="utf-8"))
        else:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise UpdateError(
            E_COMPATIBILITY,
            f"Não foi possível ler {path.name}: {exc}",
            details={"path": str(path)},
        ) from exc
    if not isinstance(data, dict):
        raise UpdateError(E_COMPATIBILITY, "Metadata TOML inválida.")
    return data


def resolve_project_root(root: str | Path) -> Path:
    """Resolve uma raiz existente e confirma que é um clone Thotharchive identificável.

    Não cria diretórios, não altera arquivos e não exige que a raiz seja um
    repositório Git. A validação de clone/working tree é responsabilidade do
    gerador; validate/apply/rollback operam sobre uma instalação identificada.
    """
    try:
        candidate = Path(root).expanduser()
        if candidate.is_symlink():
            raise UpdateError(E_COMPATIBILITY, "A raiz do projeto não pode ser um symlink.")
        resolved = candidate.resolve(strict=True)
        if not resolved.is_dir():
            raise UpdateError(E_COMPATIBILITY, "A raiz informada não é um diretório.")
        pyproject = resolved / "pyproject.toml"
        if pyproject.is_symlink() or not pyproject.is_file():
            raise UpdateError(
                E_COMPATIBILITY,
                "Raiz inválida: pyproject.toml ausente, não regular ou symlink.",
                details={"root": str(resolved)},
            )
        metadata = _load_toml(pyproject)
        project = metadata.get("project")
        if not isinstance(project, dict):
            raise UpdateError(E_COMPATIBILITY, "pyproject.toml não contém a seção [project].")
        name = project.get("name")
        if not isinstance(name, str) or name.casefold().replace("_", "-") != _PROJECT_NAME:
            raise UpdateError(
                E_COMPATIBILITY,
                "A raiz informada não identifica um projeto Thotharchive.",
                details={"project_name": name},
            )
        version = project.get("version")
        if not isinstance(version, str) or not _NUMERIC_VERSION.fullmatch(version):
            raise UpdateError(
                E_COMPATIBILITY,
                "Versão ausente ou não suportada em [project].version; use números separados por pontos.",
                details={"version": version},
            )
        return resolved
    except UpdateError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise UpdateError(
            E_COMPATIBILITY,
            f"Não foi possível resolver a raiz do projeto: {exc}",
            details={"root": str(root)},
        ) from exc


def read_project_metadata(root: str | Path) -> dict[str, Any]:
    """Retorna uma cópia da seção [project] após validar a raiz."""
    resolved = resolve_project_root(root)
    data = _load_toml(resolved / "pyproject.toml")
    project = data["project"]
    return dict(project)


def read_project_version(root: str | Path) -> str:
    """Obtém a versão exclusivamente de [project].version em pyproject.toml."""
    return str(read_project_metadata(root)["version"])


def read_cli_version(project_root: str | Path) -> str:
    """Lê a versão do checkout; em instalação wheel usa metadata gerada do pyproject."""
    root = Path(project_root).expanduser()
    if (root / "pyproject.toml").exists() or (root / "pyproject.toml").is_symlink():
        return read_project_version(root)
    try:
        version = importlib_metadata.version(_PROJECT_NAME)
    except importlib_metadata.PackageNotFoundError as exc:
        raise UpdateError(
            E_COMPATIBILITY,
            "Não foi possível determinar a versão: pyproject.toml ausente e distribuição thotharchive não instalada.",
        ) from exc
    if not isinstance(version, str) or not _NUMERIC_VERSION.fullmatch(version):
        raise UpdateError(E_COMPATIBILITY, f"Versão instalada não suportada: {version!r}")
    return version
