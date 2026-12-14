"""Journal transacional mínimo, persistido atomicamente fora dos dados do acervo."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .errors import E_IO, E_ROLLBACK, UpdateError

STATES = frozenset(
    {"CREATED", "VALIDATED", "APPLYING", "APPLIED", "ROLLING_BACK", "ROLLED_BACK", "FAILED", "RECOVERY_REQUIRED"}
)
_TRANSITIONS = {
    "CREATED": {"VALIDATED", "FAILED"},
    "VALIDATED": {"APPLYING", "FAILED"},
    "APPLYING": {"APPLIED", "ROLLING_BACK", "FAILED", "RECOVERY_REQUIRED"},
    "APPLIED": {"ROLLING_BACK"},
    "ROLLING_BACK": {"ROLLED_BACK", "FAILED", "RECOVERY_REQUIRED"},
    "ROLLED_BACK": set(),
    "FAILED": {"RECOVERY_REQUIRED", "ROLLING_BACK"},
    "RECOVERY_REQUIRED": {"ROLLING_BACK", "FAILED"},
}
_TX_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except OSError as exc:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise UpdateError(E_IO, f"Falha ao persistir journal: {exc}") from exc


class TransactionJournal:
    """Registra estado e eventos; não aplica arquivos nem executa rollback."""

    def __init__(self, root: Path, transaction_id: str, data: dict):
        self.root = Path(root).resolve()
        self.transaction_id = transaction_id
        self.directory = self.root / ".thoth-update" / "transactions" / transaction_id
        self.path = self.directory / "journal.json"
        self.data = data

    @classmethod
    def create(cls, root: str | Path, transaction_id: str) -> "TransactionJournal":
        if not isinstance(transaction_id, str) or not _TX_ID.fullmatch(transaction_id) or transaction_id in {".", ".."}:
            raise UpdateError(E_ROLLBACK, "Identificador de transação inválido.")
        root_path = Path(root).resolve()
        if not root_path.is_dir():
            raise UpdateError(E_IO, f"Raiz do projeto não existe ou não é diretório: {root_path}")
        journal = cls(root_path, transaction_id, {
            "journal_format": "thotharchive.transaction/v1",
            "transaction_id": transaction_id,
            "state": "CREATED",
            "created_at": _utc_now(),
            "updated_at": _utc_now(),
            "events": [{"state": "CREATED", "at": _utc_now()}],
        })
        journal._check_location()
        if journal.directory.exists():
            raise UpdateError(E_ROLLBACK, f"Transação já existe: {transaction_id}")
        journal._save()
        return journal

    def _check_location(self) -> None:
        current = self.root
        for part in (".thoth-update", "transactions", self.transaction_id):
            current = current / part
            if current.is_symlink():
                raise UpdateError(E_ROLLBACK, "Symlink não permitido no caminho do journal.")
        try:
            resolved = self.directory.resolve(strict=False)
            resolved.relative_to(self.root)
            if resolved != self.directory:
                raise ValueError("caminho resolvido difere do caminho esperado")
        except ValueError as exc:
            raise UpdateError(E_ROLLBACK, "Diretório do journal escapa da raiz do projeto.") from exc

    def _save(self) -> None:
        self._check_location()
        _atomic_json(self.path, self.data)

    @property
    def state(self) -> str:
        return self.data["state"]

    def transition(self, new_state: str, *, detail: str | None = None) -> None:
        if new_state not in STATES or new_state not in _TRANSITIONS[self.state]:
            raise UpdateError(E_ROLLBACK, f"Transição inválida: {self.state} -> {new_state}")
        event = {"state": new_state, "at": _utc_now()}
        if detail:
            event["detail"] = detail
        self.data["state"] = new_state
        self.data["updated_at"] = event["at"]
        self.data["events"].append(event)
        self._save()
