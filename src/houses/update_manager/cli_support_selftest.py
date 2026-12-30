"""Autotestes da resolução de raiz e metadata para UP-6A."""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import patch

from .errors import UpdateError
from .cli_support import (
    read_cli_version,
    read_project_metadata,
    read_project_version,
    resolve_project_root,
)


def _project(root: Path, *, name: str = "thotharchive", version: str = "1.0.0") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "{version}"\n',
        encoding="utf-8",
    )
    return root


def _rejects(callable_, *args) -> None:
    try:
        callable_(*args)
    except UpdateError:
        return
    raise AssertionError(f"{callable_.__name__} aceitou entrada inválida")


def run_cli_support_self_tests() -> dict[str, str]:
    with tempfile.TemporaryDirectory(prefix="thoth-up6a-") as temp:
        base = Path(temp)
        valid = _project(base / "valid")
        resolved = resolve_project_root(valid)
        assert resolved == valid.resolve()
        assert read_project_version(valid) == "1.0.0"
        assert read_cli_version(valid) == "1.0.0"
        assert read_project_metadata(valid)["name"] == "thotharchive"

        with patch(
            "src.houses.update_manager.cli_support.importlib_metadata.version",
            return_value="1.0.0",
        ):
            assert read_cli_version(base / "installed-site-packages") == "1.0.0"

        _rejects(resolve_project_root, base / "missing")
        _rejects(resolve_project_root, _project(base / "wrong-name", name="other"))
        _rejects(resolve_project_root, _project(base / "bad-version", version="v1"))

        malformed = base / "malformed"
        malformed.mkdir()
        (malformed / "pyproject.toml").write_text("[project\n", encoding="utf-8")
        _rejects(resolve_project_root, malformed)

        not_project = base / "file-root"
        not_project.write_text("not a directory", encoding="utf-8")
        _rejects(resolve_project_root, not_project)

        link = base / "root-link"
        try:
            link.symlink_to(valid, target_is_directory=True)
        except (OSError, NotImplementedError):
            pass
        else:
            _rejects(resolve_project_root, link)

        pyproject_link_root = base / "pyproject-link"
        pyproject_link_root.mkdir()
        try:
            (pyproject_link_root / "pyproject.toml").symlink_to(valid / "pyproject.toml")
        except (OSError, NotImplementedError):
            pass
        else:
            _rejects(resolve_project_root, pyproject_link_root)

    return {
        "cli_root_resolution": "OK",
        "cli_metadata_version": "OK",
        "cli_installed_metadata_fallback": "OK",
        "cli_reject_invalid_roots": "OK",
        "cli_reject_symlinks": "OK",
    }


if __name__ == "__main__":
    for name, status in run_cli_support_self_tests().items():
        print(f"{name}: {status}")
