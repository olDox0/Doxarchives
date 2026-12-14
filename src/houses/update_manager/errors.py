"""Erros tipados do núcleo de atualização do Thotharchive."""

from __future__ import annotations


class UpdateError(Exception):
    """Falha operacional identificável por código estável."""

    def __init__(self, code: str, message: str, *, details: dict | None = None):
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(f"{code}: {message}")


E_MANIFEST = "E_MANIFEST"
E_HASH = "E_HASH"
E_PATH = "E_PATH"
E_PROTECTED = "E_PROTECTED"
E_COMPATIBILITY = "E_COMPATIBILITY"
E_DEPENDENCY = "E_DEPENDENCY"
E_CONFLICT = "E_CONFLICT"
E_IO = "E_IO"
E_ROLLBACK = "E_ROLLBACK"
