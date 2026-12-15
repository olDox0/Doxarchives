"""Núcleo do gerenciador de atualizações do Thotharchive (UP-2/UP-3)."""

from .errors import UpdateError
from .integrity import sha256_bytes, sha256_file, sha256_stream
from .file_ops import atomic_write_bytes
from .manifest import ManifestFile, UpdateManifest, parse_manifest
from .paths import normalize_package_path, resolve_package_target, validate_unique_paths
from .generator import generate_update_package

__all__ = [
    "ManifestFile", "UpdateError", "UpdateManifest", "atomic_write_bytes", "generate_update_package", "normalize_package_path",
    "parse_manifest", "resolve_package_target", "sha256_bytes", "sha256_file",
    "sha256_stream", "validate_unique_paths",
]
