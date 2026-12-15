"""Autotestes UP-5: rollback apenas em instalações temporárias."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from .applicator import apply_update_package
from .applicator_selftest import _zip
from .errors import UpdateError
from .journal import OperationLock
from .recovery import rollback_update_transaction


def _project(root: Path) -> None:
    root.mkdir()
    (root / "pyproject.toml").write_text(
        '[project]\nname = "thotharchive"\nversion = "1.0.0"\n',
        encoding="utf-8",
    )
    (root / "src").mkdir()
    (root / "src" / "existing.py").write_bytes(b"old-content")


def _apply(base: Path, name: str = "package.zip") -> tuple[Path, dict]:
    root = base / "project"
    _project(root)
    package = base / name
    _zip(package, {
        "src/existing.py": b"updated-content",
        "src/new_module.py": b"NEW = True\n",
    })
    result = apply_update_package(package, root, replace_existing=True)
    return root, result


def run_recovery_self_tests() -> dict[str, str]:
    with tempfile.TemporaryDirectory(prefix="thoth-up5-basic-") as temp:
        base = Path(temp)
        root, applied = _apply(base)
        result = rollback_update_transaction(root, applied["transaction_id"])
        assert result["rolled_back"] and result["state"] == "ROLLED_BACK"
        assert (root / "src" / "existing.py").read_bytes() == b"old-content"
        assert not (root / "src" / "new_module.py").exists()
        repeated = rollback_update_transaction(root, applied["transaction_id"])
        assert repeated["already_rolled_back"] is True

    with tempfile.TemporaryDirectory(prefix="thoth-up5-conflict-") as temp:
        base = Path(temp)
        root, applied = _apply(base)
        created = root / "src" / "new_module.py"
        created.write_bytes(b"local-edit")
        try:
            rollback_update_transaction(root, applied["transaction_id"])
        except UpdateError as exc:
            assert exc.code == "E_ROLLBACK"
            assert exc.details.get("cause") == "E_CONFLICT"
        else:
            raise AssertionError("Rollback sobrescreveu arquivo alterado localmente")
        assert created.read_bytes() == b"local-edit"
        # Após resolver o conflito restaurando o conteúdo aplicado, a mesma
        # transação pode continuar sem repetir operações já concluídas.
        created.write_bytes(b"NEW = True\n")
        resumed = rollback_update_transaction(root, applied["transaction_id"])
        assert resumed["state"] == "ROLLED_BACK"

    with tempfile.TemporaryDirectory(prefix="thoth-up5-replaced-conflict-") as temp:
        base = Path(temp)
        root, applied = _apply(base)
        replaced = root / "src" / "existing.py"
        replaced.write_bytes(b"local-replacement")
        try:
            rollback_update_transaction(root, applied["transaction_id"])
        except UpdateError as exc:
            assert exc.code == "E_ROLLBACK"
            assert exc.details.get("cause") == "E_CONFLICT"
        else:
            raise AssertionError("Rollback sobrescreveu arquivo substituído e editado localmente")
        assert replaced.read_bytes() == b"local-replacement"

    with tempfile.TemporaryDirectory(prefix="thoth-up5-backup-") as temp:
        base = Path(temp)
        root, applied = _apply(base)
        backup = Path(applied["backup_directory"]) / "src" / "existing.py"
        backup.write_bytes(b"corrupted")
        try:
            rollback_update_transaction(root, applied["transaction_id"])
        except UpdateError as exc:
            assert exc.code == "E_ROLLBACK"
            assert exc.details.get("cause") == "E_HASH"
        else:
            raise AssertionError("Backup corrompido foi utilizado")
        assert (root / "src" / "existing.py").read_bytes() == b"updated-content"
        backup.write_bytes(b"old-content")
        resumed = rollback_update_transaction(root, applied["transaction_id"])
        assert resumed["state"] == "ROLLED_BACK"
        assert (root / "src" / "existing.py").read_bytes() == b"old-content"

    with tempfile.TemporaryDirectory(prefix="thoth-up5-backup-missing-") as temp:
        base = Path(temp)
        root, applied = _apply(base)
        backup = Path(applied["backup_directory"]) / "src" / "existing.py"
        backup.unlink()
        try:
            rollback_update_transaction(root, applied["transaction_id"])
        except UpdateError as exc:
            assert exc.code == "E_ROLLBACK"
        else:
            raise AssertionError("Rollback aceitou backup ausente")
        assert (root / "src" / "existing.py").read_bytes() == b"updated-content"

    with tempfile.TemporaryDirectory(prefix="thoth-up5-plan-integrity-") as temp:
        base = Path(temp)
        root, applied = _apply(base)
        journal_path = Path(applied["journal"])
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        journal["metadata"]["files"][0]["new_sha256"] = "0" * 64
        journal_path.write_text(json.dumps(journal), encoding="utf-8")
        try:
            rollback_update_transaction(root, applied["transaction_id"])
        except UpdateError as exc:
            assert exc.code == "E_ROLLBACK"
        else:
            raise AssertionError("Plano de arquivos alterado foi aceito")
        assert (root / "src" / "existing.py").read_bytes() == b"updated-content"

    with tempfile.TemporaryDirectory(prefix="thoth-up5-crash-window-") as temp:
        base = Path(temp)
        root, applied = _apply(base)
        journal_path = Path(applied["journal"])
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        # Simula encerramento após replace atômico, antes de atualizar status.
        journal["events"].pop()  # remove o evento APPLIED; o último passa a ser APPLYING
        journal["state"] = "APPLYING"
        journal["metadata"]["files"][0]["status"] = "prepared"
        journal_path.write_text(json.dumps(journal), encoding="utf-8")
        result = rollback_update_transaction(root, applied["transaction_id"])
        assert result["state"] == "ROLLED_BACK"
        assert (root / "src" / "existing.py").read_bytes() == b"old-content"

    with tempfile.TemporaryDirectory(prefix="thoth-up5-lock-") as temp:
        base = Path(temp)
        root, applied = _apply(base)
        try:
            with OperationLock(root, "test-holder"):
                rollback_update_transaction(root, applied["transaction_id"])
        except UpdateError as exc:
            assert exc.code == "E_ROLLBACK"
        else:
            raise AssertionError("Rollback concorrente não respeitou o lock")

    with tempfile.TemporaryDirectory(prefix="thoth-up5-legacy-") as temp:
        base = Path(temp)
        root, applied = _apply(base)
        journal_path = Path(applied["journal"])
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        journal["events"].pop()  # simula interrupção ainda durante APPLYING
        journal["state"] = "APPLYING"
        journal["events"].append({"state": "RECOVERY_REQUIRED", "at": journal["updated_at"], "detail": "legacy fixture"})
        journal["state"] = "RECOVERY_REQUIRED"
        journal["metadata"].pop("file_plan_complete")
        journal_path.write_text(json.dumps(journal), encoding="utf-8")
        try:
            rollback_update_transaction(root, applied["transaction_id"])
        except UpdateError as exc:
            assert exc.code == "E_ROLLBACK"
        else:
            raise AssertionError("Journal UP-4 incompleto foi aceito para rollback")

    with tempfile.TemporaryDirectory(prefix="thoth-up5-malformed-plan-") as temp:
        base = Path(temp)
        root, applied = _apply(base)
        journal_path = Path(applied["journal"])
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        journal["metadata"]["files"][0] = "malformed-record"
        journal_path.write_text(json.dumps(journal), encoding="utf-8")
        try:
            rollback_update_transaction(root, applied["transaction_id"])
        except UpdateError as exc:
            assert exc.code == "E_ROLLBACK"
        else:
            raise AssertionError("Journal com registro não-objeto foi aceito")
        assert (root / "src" / "existing.py").read_bytes() == b"updated-content"

    return {
        "rollback_replace_and_create": "OK",
        "rollback_idempotent": "OK",
        "reject_post_update_edit": "OK",
        "reject_replaced_file_edit": "OK",
        "reject_corrupt_backup": "OK",
        "reject_missing_backup": "OK",
        "resume_after_conflict_resolution": "OK",
        "resume_after_backup_repair": "OK",
        "reject_tampered_file_plan": "OK",
        "recover_apply_crash_window": "OK",
        "operation_lock": "OK",
        "reject_legacy_incomplete_journal": "OK",\n        "reject_malformed_file_record": "OK",
    }


if __name__ == "__main__":
    for name, status in run_recovery_self_tests().items():
        print(f"{name}: {status}")
