"""Rollback seguro e idempotente de transações UP-4/UP-5.

A recuperação nunca sobrescreve conteúdo que não corresponda ao hash antigo
ou ao hash aplicado pela própria transação. Bancos e dados operacionais não
são destinos autorizados pelo resolvedor de caminhos.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .errors import E_CONFLICT, E_HASH, E_PATH, E_ROLLBACK, UpdateError
from .file_ops import atomic_write_bytes
from .integrity import sha256_file
from .journal import OperationLock, TransactionJournal
from .paths import resolve_package_target

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_ALLOWED_STATES = {
    "CREATED", "VALIDATED", "APPLYING", "APPLIED", "ROLLING_BACK",
    "FAILED", "RECOVERY_REQUIRED",
}


def _validate_file_plan(journal: TransactionJournal) -> list[dict[str, Any]]:
    metadata = journal.data["metadata"]
    records = metadata.get("files")
    if not isinstance(records, list):
        raise UpdateError(E_ROLLBACK, "Journal não contém uma lista de arquivos recuperável.")

    # UP-4 antigo registrava cada arquivo depois da escrita. Um journal
    # interrompido pode, portanto, omitir a última escrita. Recusar rollback
    # nesses casos é mais seguro do que declarar recuperação completa.
    plan_complete = metadata.get("file_plan_complete")
    if "file_plan_complete" in metadata and plan_complete is not True:
        raise UpdateError(E_ROLLBACK, "Marcador de completude do plano inválido.")
    if plan_complete is not True and journal.state != "APPLIED":
        raise UpdateError(
            E_ROLLBACK,
            "Journal legado sem plano completo; não é possível provar que todos os arquivos alterados estão registrados.",
        )
    if plan_complete is True:
        if any(not isinstance(record, dict) for record in records):
            raise UpdateError(E_ROLLBACK, "Registro de arquivo inválido no journal.")
        plan_count = metadata.get("file_plan_count")
        if isinstance(plan_count, bool) or not isinstance(plan_count, int) or plan_count != len(records):
            raise UpdateError(E_ROLLBACK, "Quantidade de arquivos diverge do plano persistido.")
        expected_plan_hash = metadata.get("file_plan_sha256")
        plan_identity = [
            {key: record.get(key) for key in ("path", "action", "old_sha256", "new_sha256", "backup")}
            for record in records
        ]
        canonical = json.dumps(
            plan_identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        if not isinstance(expected_plan_hash, str) or hashlib.sha256(canonical).hexdigest() != expected_plan_hash:
            raise UpdateError(E_ROLLBACK, "Hash do plano de arquivos diverge do journal.")

    seen: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            raise UpdateError(E_ROLLBACK, "Registro de arquivo inválido no journal.")
        relative = record.get("path")
        if not isinstance(relative, str):
            raise UpdateError(E_ROLLBACK, "Caminho ausente no registro do journal.")
        target = resolve_package_target(journal.root, relative)
        key = relative.casefold()
        if key in seen:
            raise UpdateError(E_ROLLBACK, f"Caminho duplicado no journal: {relative}")
        seen.add(key)

        action = record.get("action")
        if action not in {"create", "replace", "unchanged"}:
            raise UpdateError(E_ROLLBACK, f"Ação inválida no journal: {relative}")
        new_hash = record.get("new_sha256")
        old_hash = record.get("old_sha256")
        if not isinstance(new_hash, str) or not _SHA256.fullmatch(new_hash):
            raise UpdateError(E_ROLLBACK, f"Hash novo inválido no journal: {relative}")
        if action == "create" and old_hash is not None:
            raise UpdateError(E_ROLLBACK, f"Hash antigo inesperado para arquivo novo: {relative}")
        if action in {"replace", "unchanged"} and (
            not isinstance(old_hash, str) or not _SHA256.fullmatch(old_hash)
        ):
            raise UpdateError(E_ROLLBACK, f"Hash antigo inválido no journal: {relative}")
        if action == "replace" and old_hash == new_hash:
            raise UpdateError(E_ROLLBACK, f"Substituição sem mudança de hash: {relative}")
        if action == "replace" and record.get("backup") != f"backup/{relative}":
            raise UpdateError(E_ROLLBACK, f"Referência de backup inválida: {relative}")
        if action != "replace" and record.get("backup") is not None:
            raise UpdateError(E_ROLLBACK, f"Backup inesperado: {relative}")
    return records


def _validated_backup(journal: TransactionJournal, record: dict[str, Any]) -> Path:
    relative = record["backup"]
    expected = f"backup/{record['path']}"
    if relative != expected:
        raise UpdateError(E_PATH, f"Caminho de backup não corresponde ao arquivo: {record['path']}")
    backup = journal.directory.joinpath(*relative.split("/"))
    current = journal.directory
    for part in relative.split("/"):
        current = current / part
        if current.is_symlink():
            raise UpdateError(E_PATH, f"Symlink no backup: {relative}")
    try:
        backup.resolve(strict=True).relative_to((journal.directory / "backup").resolve(strict=True))
    except (OSError, ValueError) as exc:
        raise UpdateError(E_PATH, f"Backup ausente ou fora da transação: {relative}") from exc
    if not backup.is_file():
        raise UpdateError(E_ROLLBACK, f"Backup não é arquivo regular: {relative}")
    if sha256_file(backup) != record["old_sha256"]:
        raise UpdateError(E_HASH, f"Hash do backup divergente: {relative}")
    return backup


def _rollback_one(journal: TransactionJournal, record: dict[str, Any]) -> str:
    action = record["action"]
    relative = record["path"]
    if action == "unchanged":
        record["status"] = "unchanged"
        return "unchanged"

    target = resolve_package_target(journal.root, relative)
    if target.is_symlink():
        raise UpdateError(E_PATH, f"Destino tornou-se symlink durante rollback: {relative}")

    if action == "replace":
        if not target.exists() or not target.is_file():
            raise UpdateError(E_CONFLICT, f"Arquivo substituído desapareceu: {relative}")
        current_hash = sha256_file(target)
        if current_hash == record["old_sha256"]:
            record["status"] = "rolled_back"
            return "already_restored"
        if current_hash != record["new_sha256"]:
            raise UpdateError(
                E_CONFLICT,
                f"Arquivo foi alterado após a atualização; rollback não sobrescreverá: {relative}",
                details={"path": relative, "current_sha256": current_hash},
            )
        backup = _validated_backup(journal, record)
        content = backup.read_bytes()
        atomic_write_bytes(
            journal.root,
            relative,
            content,
            expected_existing_sha256=record["new_sha256"],
        )
        if sha256_file(target) != record["old_sha256"]:
            raise UpdateError(E_HASH, f"Hash após restauração não confere: {relative}")
        record["status"] = "rolled_back"
        return "restored"

    if not target.exists():
        record["status"] = "rolled_back"
        return "already_removed"
    if not target.is_file():
        raise UpdateError(E_CONFLICT, f"Destino criado deixou de ser arquivo regular: {relative}")
    current_hash = sha256_file(target)
    if current_hash != record["new_sha256"]:
        raise UpdateError(
            E_CONFLICT,
            f"Arquivo criado foi alterado após a atualização; rollback não o removerá: {relative}",
            details={"path": relative, "current_sha256": current_hash},
        )
    # Revalida imediatamente antes da remoção; não remove conteúdo de terceiros.
    if target.is_symlink() or sha256_file(target) != record["new_sha256"]:
        raise UpdateError(E_CONFLICT, f"Arquivo mudou durante o rollback: {relative}")
    target.unlink()
    if target.exists():
        raise UpdateError(E_ROLLBACK, f"Arquivo criado não foi removido: {relative}")
    record["status"] = "rolled_back"
    return "removed"


def _rollback_locked(project_root: str | Path, transaction_id: str) -> dict[str, Any]:
    journal = TransactionJournal.load(project_root, transaction_id)
    if journal.state == "ROLLED_BACK":
        return {
            "rolled_back": True,
            "already_rolled_back": True,
            "transaction_id": transaction_id,
            "state": journal.state,
            "restored": 0,
            "removed": 0,
            "unchanged": 0,
        }
    if journal.state not in _ALLOWED_STATES:
        raise UpdateError(E_ROLLBACK, f"Estado não recuperável para rollback: {journal.state}")

    records = _validate_file_plan(journal)
    if journal.state != "ROLLING_BACK":
        journal.transition("ROLLING_BACK", detail="Rollback solicitado; validação do plano concluída.")

    counts = {"restored": 0, "removed": 0, "unchanged": 0, "already_restored": 0, "already_removed": 0}
    try:
        for record in reversed(records):
            outcome = _rollback_one(journal, record)
            counts[outcome] = counts.get(outcome, 0) + 1
            journal._save()
        journal.transition("ROLLED_BACK", detail="Todos os arquivos da transação foram revertidos e verificados.")
    except UpdateError as exc:
        try:
            journal.transition("RECOVERY_REQUIRED", detail=f"Rollback interrompido: {exc.code}: {exc.message}")
        except UpdateError:
            pass
        raise UpdateError(
            E_ROLLBACK,
            f"Rollback interrompido na transação {transaction_id}: {exc.message}",
            details={"cause": exc.code, **exc.details},
        ) from exc
    except OSError as exc:
        try:
            journal.transition("RECOVERY_REQUIRED", detail=f"Falha de I/O durante rollback: {exc}")
        except UpdateError:
            pass
        raise UpdateError(E_ROLLBACK, f"Falha de I/O durante rollback: {exc}") from exc

    return {
        "rolled_back": True,
        "already_rolled_back": False,
        "transaction_id": transaction_id,
        "state": journal.state,
        **counts,
    }


def rollback_update_transaction(
    project_root: str | Path,
    transaction_id: str,
    *,
    expected_inspection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Reverte sob lock; pode exigir correspondência com o journal confirmado pelo operador."""
    root = Path(project_root).resolve()
    with OperationLock(root, f"rollback:{transaction_id}"):
        if expected_inspection is not None:
            current = inspect_update_transaction(root, transaction_id)
            if current != expected_inspection:
                raise UpdateError(
                    E_CONFLICT,
                    "O journal mudou após a confirmação; rollback cancelado. Inspecione novamente.",
                )
        return _rollback_locked(root, transaction_id)


def recover_update_transaction(
    project_root: str | Path,
    transaction_id: str,
    *,
    expected_inspection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Retoma rollback interrompido sob lock e valida o journal confirmado."""
    return rollback_update_transaction(
        project_root,
        transaction_id,
        expected_inspection=expected_inspection,
    )


def inspect_update_transaction(project_root: str | Path, transaction_id: str) -> dict[str, Any]:
    """Lê e valida o journal/plano sem adquirir lock nem modificar a instalação."""
    journal = TransactionJournal.load(project_root, transaction_id)
    records = _validate_file_plan(journal)
    metadata = journal.data["metadata"]
    return {
        "transaction_id": transaction_id,
        "state": journal.state,
        "created_at": journal.data["created_at"],
        "updated_at": journal.data["updated_at"],
        "project": metadata.get("project"),
        "previous_version": metadata.get("previous_version"),
        "applied_version": metadata.get("applied_version"),
        "source_commit": metadata.get("source_commit"),
        "archive_sha256": metadata.get("archive_sha256"),
        "file_count": len(records),
        "create_count": sum(item["action"] == "create" for item in records),
        "replace_count": sum(item["action"] == "replace" for item in records),
        "unchanged_count": sum(item["action"] == "unchanged" for item in records),
        "files": [
            {
                "path": item["path"],
                "action": item["action"],
                "status": item.get("status"),
            }
            for item in records
        ],
        "events": list(journal.data["events"]),
    }
