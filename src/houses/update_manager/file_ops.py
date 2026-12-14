"""Operações atômicas de arquivo com política de conflito conservadora."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from .errors import E_CONFLICT, E_IO, UpdateError
from .integrity import sha256_file, sha256_bytes
from .paths import resolve_package_target


def atomic_write_bytes(
    root: str | Path,
    relative_path: str,
    content: bytes,
    *,
    expected_existing_sha256: str | None = None,
) -> str:
    """Cria/substitui um arquivo autorizado por replace atômico.

    Arquivo existente só é substituído quando o hash atual é informado e confere.
    A criação exige que o destino ainda não exista. Backup/rollback são etapas
    superiores e não são executadas por esta primitiva.
    """
    if not isinstance(content, bytes):
        raise TypeError("content deve ser bytes")
    target = resolve_package_target(Path(root), relative_path)
    if target.is_symlink():
        raise UpdateError(E_CONFLICT, f"Destino é symlink: {relative_path}")

    exists = target.exists()
    if exists:
        if not target.is_file():
            raise UpdateError(E_CONFLICT, f"Destino existente não é arquivo regular: {relative_path}")
        if expected_existing_sha256 is None:
            raise UpdateError(E_CONFLICT, f"Destino já existe; substituição exige hash esperado: {relative_path}")
        current_hash = sha256_file(target)
        if current_hash != expected_existing_sha256:
            raise UpdateError(E_CONFLICT, f"Arquivo mudou desde o preflight: {relative_path}")
    elif expected_existing_sha256 is not None:
        raise UpdateError(E_CONFLICT, f"Arquivo esperado para substituição não existe: {relative_path}")

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target = resolve_package_target(Path(root), relative_path)
        if target.is_symlink():
            raise UpdateError(E_CONFLICT, f"Destino tornou-se symlink: {relative_path}")
        fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".update-tmp", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            if expected_existing_sha256 is None:
                if target.exists():
                    raise UpdateError(E_CONFLICT, f"Destino apareceu durante a escrita: {relative_path}")
            elif not target.is_file() or sha256_file(target) != expected_existing_sha256:
                raise UpdateError(E_CONFLICT, f"Arquivo mudou durante a escrita: {relative_path}")
            os.replace(temp_name, target)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
    except UpdateError:
        raise
    except OSError as exc:
        raise UpdateError(E_IO, f"Falha ao gravar {relative_path}: {exc}") from exc
    return sha256_bytes(content)
