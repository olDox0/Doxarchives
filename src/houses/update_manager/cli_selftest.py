"""Autotestes da CLI UP-6B; todos os projetos e pacotes são temporários."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from click.testing import CliRunner

from .cli import update_group


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def _make_project(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "thotharchive"\nversion = "1.0.0"\n'
        'requires-python = ">=3.10"\ndependencies = []\n',
        encoding="utf-8",
    )
    (root / "requirements.txt").write_text("", encoding="utf-8")
    (root / "metalcraft.toml").write_text("", encoding="utf-8")
    (root / "thoth_cli.py").write_text("# fixture CLI\n", encoding="utf-8")
    source = root / "src"
    source.mkdir()
    (source / "sample.py").write_text("VALUE = 1\n", encoding="utf-8")

    _git(root, "init")
    _git(root, "config", "user.name", "Thotharchive Selftest")
    _git(root, "config", "user.email", "selftest@example.invalid")
    _git(root, "add", "pyproject.toml", "requirements.txt", "metalcraft.toml", "thoth_cli.py", "src/sample.py")
    _git(root, "commit", "-m", "fixture")
    return root


def _build(runner: CliRunner, root: Path, archive: Path):
    return runner.invoke(
        update_group,
        ["build", "--root", str(root), "--out", str(archive)],
    )


def run_cli_self_tests() -> dict[str, str]:
    results: dict[str, str] = {}
    runner = CliRunner()

    with tempfile.TemporaryDirectory(prefix="thoth-up6b-build-") as temp:
        base = Path(temp)
        root = _make_project(base / "project")
        archive = base / "artifacts" / "thotharchive-update.zip"
        result = _build(runner, root, archive)
        assert result.exit_code == 0, result.output + repr(result.exception)
        assert archive.is_file()
        assert archive.with_suffix(".report.json").is_file()
        assert "Pacote gerado:" in result.output
        assert "SHA-256:" in result.output
        results["cli_build"] = "OK"

    with tempfile.TemporaryDirectory(prefix="thoth-up6b-validate-") as temp:
        base = Path(temp)
        root = _make_project(base / "project")
        archive = base / "artifacts" / "update.zip"
        built = _build(runner, root, archive)
        assert built.exit_code == 0, built.output + repr(built.exception)

        before = {
            item.relative_to(root).as_posix(): item.read_bytes()
            for item in root.rglob("*")
            if item.is_file()
        }
        result = runner.invoke(
            update_group,
            ["validate", str(archive), "--root", str(root)],
        )
        assert result.exit_code == 0, result.output + repr(result.exception)
        assert "nenhuma alteração foi realizada" in result.output
        assert "inalterados=5" in result.output
        after = {
            item.relative_to(root).as_posix(): item.read_bytes()
            for item in root.rglob("*")
            if item.is_file()
        }
        assert before == after
        assert not (root / ".thoth-update").exists()
        results["cli_validate_read_only"] = "OK"

    with tempfile.TemporaryDirectory(prefix="thoth-up6b-conflict-") as temp:
        base = Path(temp)
        source = _make_project(base / "source")
        archive = base / "artifacts" / "update.zip"
        built = _build(runner, source, archive)
        assert built.exit_code == 0, built.output + repr(built.exception)

        target = base / "target"
        target.mkdir()
        (target / "pyproject.toml").write_text(
            (source / "pyproject.toml").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        (target / "thoth_cli.py").write_text("# local modification\n", encoding="utf-8")

        conflict = runner.invoke(
            update_group,
            ["validate", str(archive), "--root", str(target)],
        )
        assert conflict.exit_code == 4, conflict.output + repr(conflict.exception)
        assert "difere do pacote" in conflict.output

        preview = runner.invoke(
            update_group,
            ["validate", str(archive), "--root", str(target), "--replace-existing"],
        )
        assert preview.exit_code == 0, preview.output + repr(preview.exception)
        assert "substituir=1" in preview.output
        assert (target / "thoth_cli.py").read_text(encoding="utf-8") == "# local modification\n"
        results["cli_conflict_and_replace_preview"] = "OK"

    with tempfile.TemporaryDirectory(prefix="thoth-up6b-errors-") as temp:
        base = Path(temp)
        invalid_root = base / "not-thotharchive"
        invalid_root.mkdir()
        (invalid_root / "pyproject.toml").write_text(
            '[project]\nname = "other-project"\nversion = "1.0.0"\n',
            encoding="utf-8",
        )
        invalid = runner.invoke(
            update_group,
            ["validate", str(base / "missing.zip"), "--root", str(invalid_root)],
        )
        assert invalid.exit_code == 3, invalid.output + repr(invalid.exception)

        bad_archive = base / "bad.zip"
        bad_archive.write_bytes(b"not a zip")
        valid_root = _make_project(base / "valid")
        malformed = runner.invoke(
            update_group,
            ["validate", str(bad_archive), "--root", str(valid_root)],
        )
        assert malformed.exit_code == 3, malformed.output + repr(malformed.exception)

        missing_options = runner.invoke(update_group, ["build"])
        assert missing_options.exit_code == 2
        results["cli_error_codes"] = "OK"

    with tempfile.TemporaryDirectory(prefix="thoth-up6b-dirty-") as temp:
        base = Path(temp)
        root = _make_project(base / "project")
        (root / "src" / "sample.py").write_text("VALUE = 2\n", encoding="utf-8")
        archive = base / "artifacts" / "update.zip"
        result = _build(runner, root, archive)
        assert result.exit_code == 4, result.output + repr(result.exception)
        assert not archive.exists()
        results["cli_build_requires_clean_tree"] = "OK"

    return results


if __name__ == "__main__":
    for name, status in run_cli_self_tests().items():
        print(f"{name}: {status}")
