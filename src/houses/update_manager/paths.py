"""Política de caminhos do pacote: allowlist e proteção de dados."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from .errors import E_PATH, E_PROTECTED, UpdateError

ALLOWED_ROOTS = frozenset({"src", "utils", "thirdparty"})
ALLOWED_FILES = frozenset(
    {"thoth_cli.py", "pyproject.toml", "requirements.txt", "metalcraft.toml"}
)
PROTECTED_PARTS = frozenset({
    "data", ".git", ".venv", "venv", ".doxoade", ".doxoade_cache",
    ".thoth-update", "__pycache__", ".cache", ".pytest_cache", "tests",
    "experiments", "build", "dist", "logs", "telemetry", "recovery_zone",
    "regression_tests", "pytest_temp_dir",
})
PROTECTED_SUFFIXES = (
    ".db", ".db-shm", ".db-wal", ".db-journal", ".sqlite", ".sqlite3",
    ".sqlite-shm", ".sqlite-wal", ".sqlite-journal", ".zim", ".zdict",
    ".ptst", ".log", ".jsonl", ".nxa", ".cache", ".pyc",
    ".exe", ".dll", ".pyd", ".so", ".dylib", ".o", ".obj",
)
_WINDOWS_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$", re.I)
_INVALID_WINDOWS = set('<>:"|?*')


def normalize_package_path(value: str) -> str:
    """Valida e devolve caminho relativo POSIX canônico, sem acessar o disco."""
    if not isinstance(value, str) or not value or "\x00" in value:
        raise UpdateError(E_PATH, "Caminho ausente ou inválido.")
    if "\\" in value or value.startswith("/") or re.match(r"^[a-zA-Z]:", value):
        raise UpdateError(E_PATH, f"Caminho absoluto ou separador ambíguo: {value!r}")

    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise UpdateError(E_PATH, f"Componente de caminho inválido: {value!r}")

    for part in parts:
        if part.endswith((".", " ")) or any(ch in _INVALID_WINDOWS or ord(ch) < 32 for ch in part):
            raise UpdateError(E_PATH, f"Nome incompatível com Windows: {value!r}")
        if _WINDOWS_RESERVED.match(part):
            raise UpdateError(E_PATH, f"Nome reservado no Windows: {value!r}")

    canonical = PurePosixPath(*parts).as_posix()
    folded_parts = {part.casefold() for part in parts}
    if folded_parts & PROTECTED_PARTS:
        raise UpdateError(E_PROTECTED, f"Destino protegido: {value!r}")
    if any(part.casefold().endswith(tuple(s.casefold() for s in PROTECTED_SUFFIXES)) for part in parts):
        raise UpdateError(E_PROTECTED, f"Tipo de arquivo protegido: {value!r}")

    top = parts[0].casefold()
    if top not in ALLOWED_ROOTS and canonical.casefold() not in ALLOWED_FILES:
        raise UpdateError(E_PATH, f"Destino fora da allowlist: {value!r}")
    return canonical


def resolve_package_target(root: Path, relative_path: str) -> Path:
    """Resolve um destino autorizado e confirma que continua dentro da raiz."""
    normalized = validate_package_file_path(relative_path)
    root_resolved = Path(root).resolve()
    target = root_resolved.joinpath(*normalized.split("/"))

    # Não seguir symlinks em nenhum componente do destino: um diretório
    # aparentemente permitido poderia redirecionar a escrita para data/.
    current = root_resolved
    for part in normalized.split("/"):
        current = current / part
        if current.is_symlink():
            raise UpdateError(E_PROTECTED, f"Symlink não permitido no destino: {relative_path!r}")

    try:
        resolved = target.resolve(strict=False)
        resolved_relative = resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise UpdateError(E_PATH, f"Destino escapa da raiz: {relative_path!r}") from exc

    # Também valida o destino real, não apenas o caminho textual do manifesto.
    validate_package_file_path(resolved_relative.as_posix())
    return target


def validate_package_file_path(value: str) -> str:
    """Valida caminho e tipo de arquivo permitido no pacote ZIP v1.

    Esta é a política autoritativa usada pelo parser do manifesto e pelo
    gerador. O aplicador nunca confia apenas no fato de o ZIP ter sido gerado
    pela ferramenta oficial.
    """
    normalized = normalize_package_path(value)
    parts = normalized.split("/")
    folded = [part.casefold() for part in parts]

    if "autopilot.py" in folded or folded[-1] == "_preview.html":
        raise UpdateError(E_PATH, f"Arquivo fora do pacote distribuível: {value!r}")

    suffix = Path(normalized).suffix.casefold()
    top = folded[0]
    if top == "src":
        frontend_prefix = "src/houses/benzaiten_gui/frontend/"
        if normalized.casefold().startswith(frontend_prefix):
            # Preserva os marcadores de pacote Python vazios do frontend,
            # sem abrir a allowlist para outros módulos Python nessa árvore.
            allowed = {".html", ".css", ".js"}
            if suffix == ".py" and Path(normalized).name.casefold() == "__init__.py":
                allowed.add(".py")
        else:
            allowed = {".py", ".pyi", ".c", ".h", ".hpp"}
    elif top in {"utils", "thirdparty"}:
        allowed = {".py", ".pyi"}
    elif normalized.casefold() in ALLOWED_FILES:
        allowed = {Path(normalized).suffix.casefold()}
    else:
        allowed = set()
    if suffix not in allowed:
        raise UpdateError(E_PATH, f"Extensão não autorizada para o destino do pacote: {value!r}")
    return normalized


def validate_unique_paths(paths: list[str]) -> list[str]:
    """Valida caminhos de pacote, normaliza e rejeita colisões de caixa (Windows)."""
    normalized = [validate_package_file_path(path) for path in paths]
    seen: set[str] = set()
    for path in normalized:
        key = path.casefold()
        if key in seen:
            raise UpdateError(E_PATH, f"Caminho duplicado ou colisão de caixa: {path!r}")
        seen.add(key)
    return normalized
