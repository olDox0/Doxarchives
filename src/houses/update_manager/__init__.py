"""Núcleo do gerenciador de atualizações do Thotharchive (UP-2 a UP-6D)."""

from .errors import UpdateError
from .integrity import sha256_bytes, sha256_file, sha256_stream
from .file_ops import atomic_write_bytes
from .manifest import ManifestFile, UpdateManifest, parse_manifest
from .paths import normalize_package_path, resolve_package_target, validate_unique_paths
from .generator import generate_update_package
from .applicator import apply_update_package, validate_update_package
from .recovery import inspect_update_transaction, recover_update_transaction, rollback_update_transaction
from .cli_support import read_cli_version, read_project_metadata, read_project_version, resolve_project_root

__all__ = [
    "ManifestFile", "UpdateError", "UpdateManifest", "apply_update_package", "atomic_write_bytes", "generate_update_package", "normalize_package_path",
    "parse_manifest", "resolve_package_target", "sha256_bytes", "sha256_file", "validate_update_package",
    "recover_update_transaction", "rollback_update_transaction", "inspect_update_transaction",
    "sha256_stream", "validate_unique_paths", "read_cli_version", "read_project_metadata", "read_project_version", "resolve_project_root",
]
