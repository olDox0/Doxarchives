"""Autotestes da CLI UP-6B–UP-6E; todos os projetos e pacotes são temporários."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from .applicator import apply_update_package
from .cli import update_group
from .journal import TransactionJournal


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

    # Verifica o registro real do grupo update na CLI de produção e as ajudas.
    from thoth_cli import cli as root_cli

    root_help = runner.invoke(root_cli, ["--help"])
    assert root_help.exit_code == 0, root_help.output + repr(root_help.exception)
    assert "update" in root_help.output
    update_help = runner.invoke(root_cli, ["update", "--help"])
    assert update_help.exit_code == 0, update_help.output + repr(update_help.exception)
    for command in ("build", "validate", "apply", "rollback", "recover"):
        help_result = runner.invoke(root_cli, ["update", command, "--help"])
        assert help_result.exit_code == 0, help_result.output + repr(help_result.exception)
        assert "--root" in help_result.output
    results["cli_registration_and_help"] = "OK"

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

        directory_archive = base / "directory-not-zip"
        directory_archive.mkdir()
        invalid_path = runner.invoke(
            update_group,
            ["validate", str(directory_archive), "--root", str(valid_root)],
        )
        assert invalid_path.exit_code == 3, invalid_path.output + repr(invalid_path.exception)

        io_archive = base / "artifacts" / "io-test.zip"
        io_build = _build(runner, valid_root, io_archive)
        assert io_build.exit_code == 0, io_build.output + repr(io_build.exception)
        with patch(
            "src.houses.update_manager.applicator.sha256_file",
            side_effect=OSError("simulated I/O failure"),
        ):
            io_failure = runner.invoke(
                update_group,
                ["validate", str(io_archive), "--root", str(valid_root)],
            )
        assert io_failure.exit_code == 5, io_failure.output + repr(io_failure.exception)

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

    with tempfile.TemporaryDirectory(prefix="thoth-up6c-apply-") as temp:
        base = Path(temp)
        source = _make_project(base / "source")
        archive = base / "artifacts" / "update.zip"
        built = _build(runner, source, archive)
        assert built.exit_code == 0, built.output + repr(built.exception)

        target = _make_project(base / "target")
        target_file = target / "src" / "sample.py"
        target_file.write_text("VALUE = 99\n", encoding="utf-8")

        denied = runner.invoke(
            update_group,
            ["apply", str(archive), "--root", str(target)],
            input="y\n",
        )
        assert denied.exit_code == 4, denied.output + repr(denied.exception)
        assert target_file.read_text(encoding="utf-8") == "VALUE = 99\n"
        assert not (target / ".thoth-update").exists()

        cancelled = runner.invoke(
            update_group,
            ["apply", str(archive), "--root", str(target), "--replace-existing"],
            input="n\n",
        )
        assert cancelled.exit_code == 0, cancelled.output + repr(cancelled.exception)
        assert "Aplicação cancelada" in cancelled.output
        assert target_file.read_text(encoding="utf-8") == "VALUE = 99\n"
        assert not (target / ".thoth-update").exists()

        applied = runner.invoke(
            update_group,
            ["apply", str(archive), "--root", str(target), "--replace-existing"],
            input="y\n",
        )
        assert applied.exit_code == 0, applied.output + repr(applied.exception)
        assert "Atualização aplicada" in applied.output
        assert "Transação:" in applied.output
        assert "SUBSTITUIR src/sample.py" in applied.output
        assert target_file.read_text(encoding="utf-8") == "VALUE = 1\n"
        journals = list((target / ".thoth-update" / "transactions").glob("*/journal.json"))
        assert len(journals) == 1
        journal = json.loads(journals[0].read_text(encoding="utf-8"))
        assert journal["state"] == "APPLIED"
        backup = journals[0].parent / "backup" / "src" / "sample.py"
        assert backup.read_text(encoding="utf-8") == "VALUE = 99\n"
        results["cli_apply_confirmation_and_backup"] = "OK"

    with tempfile.TemporaryDirectory(prefix="thoth-up6c-plan-change-") as temp:
        base = Path(temp)
        source = _make_project(base / "source")
        archive = base / "artifacts" / "update.zip"
        built = _build(runner, source, archive)
        assert built.exit_code == 0, built.output + repr(built.exception)

        target = _make_project(base / "target")
        target_file = target / "src" / "sample.py"
        target_file.write_text("VALUE = 99\n", encoding="utf-8")

        def mutate_after_confirmation(*args, **kwargs):
            target_file.write_text("VALUE = 100\n", encoding="utf-8")
            return True

        with patch("src.houses.update_manager.cli.click.confirm", side_effect=mutate_after_confirmation):
            changed = runner.invoke(
                update_group,
                ["apply", str(archive), "--root", str(target), "--replace-existing"],
            )
        assert changed.exit_code == 4, changed.output + repr(changed.exception)
        assert "plano de arquivos mudou" in changed.output
        assert target_file.read_text(encoding="utf-8") == "VALUE = 100\n"
        assert not (target / ".thoth-update" / "transactions").exists()
        results["cli_apply_rejects_plan_change_after_confirmation"] = "OK"

    with tempfile.TemporaryDirectory(prefix="thoth-up6d-rollback-") as temp:
        base = Path(temp)
        source = _make_project(base / "source")
        archive = base / "artifacts" / "update.zip"
        built = _build(runner, source, archive)
        assert built.exit_code == 0, built.output + repr(built.exception)

        target = _make_project(base / "target")
        target_file = target / "src" / "sample.py"
        target_file.write_text("VALUE = 99\n", encoding="utf-8")
        applied = apply_update_package(archive, target, replace_existing=True)
        transaction_id = applied["transaction_id"]

        cancelled = runner.invoke(
            update_group,
            ["rollback", transaction_id, "--root", str(target)],
            input="n\n",
        )
        assert cancelled.exit_code == 0, cancelled.output + repr(cancelled.exception)
        assert "Operação cancelada" in cancelled.output
        assert target_file.read_text(encoding="utf-8") == "VALUE = 1\n"
        journal = TransactionJournal.load(target, transaction_id)
        assert journal.state == "APPLIED"

        rolled = runner.invoke(
            update_group,
            ["rollback", transaction_id, "--root", str(target)],
            input="y\n",
        )
        assert rolled.exit_code == 0, rolled.output + repr(rolled.exception)
        assert "Rollback concluído" in rolled.output
        assert "Estado: ROLLED_BACK" in rolled.output
        assert target_file.read_text(encoding="utf-8") == "VALUE = 99\n"

        repeated = runner.invoke(
            update_group,
            ["rollback", transaction_id, "--root", str(target)],
            input="y\n",
        )
        assert repeated.exit_code == 0, repeated.output + repr(repeated.exception)
        assert "já está totalmente revertida" in repeated.output
        results["cli_rollback_confirmation_and_idempotency"] = "OK"

    with tempfile.TemporaryDirectory(prefix="thoth-up6d-recover-") as temp:
        base = Path(temp)
        source = _make_project(base / "source")
        archive = base / "artifacts" / "update.zip"
        built = _build(runner, source, archive)
        assert built.exit_code == 0, built.output + repr(built.exception)

        target = _make_project(base / "target")
        target_file = target / "src" / "sample.py"
        target_file.write_text("VALUE = 99\n", encoding="utf-8")
        applied = apply_update_package(archive, target, replace_existing=True)
        transaction_id = applied["transaction_id"]

        wrong_state = runner.invoke(
            update_group,
            ["recover", transaction_id, "--root", str(target)],
            input="y\n",
        )
        assert wrong_state.exit_code == 6
        assert "recover só retoma rollback interrompido" in wrong_state.output

        target_file.write_text("LOCAL EDIT\n", encoding="utf-8")
        interrupted = runner.invoke(
            update_group,
            ["rollback", transaction_id, "--root", str(target)],
            input="y\n",
        )
        assert interrupted.exit_code == 6, interrupted.output + repr(interrupted.exception)
        assert target_file.read_text(encoding="utf-8") == "LOCAL EDIT\n"
        assert TransactionJournal.load(target, transaction_id).state == "RECOVERY_REQUIRED"

        target_file.write_text("VALUE = 1\n", encoding="utf-8")
        cancelled = runner.invoke(
            update_group,
            ["recover", transaction_id, "--root", str(target)],
            input="n\n",
        )
        assert cancelled.exit_code == 0, cancelled.output + repr(cancelled.exception)
        assert TransactionJournal.load(target, transaction_id).state == "RECOVERY_REQUIRED"

        recovered = runner.invoke(
            update_group,
            ["recover", transaction_id, "--root", str(target)],
            input="y\n",
        )
        assert recovered.exit_code == 0, recovered.output + repr(recovered.exception)
        assert "Recuperação concluída" in recovered.output
        assert TransactionJournal.load(target, transaction_id).state == "ROLLED_BACK"
        assert target_file.read_text(encoding="utf-8") == "VALUE = 99\n"
        results["cli_recover_resumes_interrupted_rollback"] = "OK"

    with tempfile.TemporaryDirectory(prefix="thoth-up6d-journal-race-") as temp:
        base = Path(temp)
        source = _make_project(base / "source")
        archive = base / "artifacts" / "update.zip"
        built = _build(runner, source, archive)
        assert built.exit_code == 0, built.output + repr(built.exception)

        target = _make_project(base / "target")
        target_file = target / "src" / "sample.py"
        target_file.write_text("VALUE = 99\n", encoding="utf-8")
        applied = apply_update_package(archive, target, replace_existing=True)
        transaction_id = applied["transaction_id"]

        def change_journal_after_confirmation(*args, **kwargs):
            journal = TransactionJournal.load(target, transaction_id)
            journal.transition("ROLLING_BACK", detail="simulated concurrent operator")
            return True

        with patch("src.houses.update_manager.cli.click.confirm", side_effect=change_journal_after_confirmation):
            raced = runner.invoke(
                update_group,
                ["rollback", transaction_id, "--root", str(target)],
            )
        assert raced.exit_code == 4, raced.output + repr(raced.exception)
        assert "journal mudou após a confirmação" in raced.output
        assert target_file.read_text(encoding="utf-8") == "VALUE = 1\n"
        assert TransactionJournal.load(target, transaction_id).state == "ROLLING_BACK"
        results["cli_rollback_rejects_journal_change_after_confirmation"] = "OK"

    return results


if __name__ == "__main__":
    for name, status in run_cli_self_tests().items():
        print(f"{name}: {status}")
