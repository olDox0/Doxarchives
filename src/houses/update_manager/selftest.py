"""Autotestes rápidos do núcleo UP-2; usam somente diretórios temporários."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from .errors import UpdateError
from .integrity import sha256_bytes
from .file_ops import atomic_write_bytes
from .journal import TransactionJournal
from .manifest import parse_manifest
from .paths import normalize_package_path
from .generator_selftest import run_generator_self_tests
from .applicator_selftest import run_applicator_self_tests
from .recovery_selftest import run_recovery_self_tests
from .cli_support_selftest import run_cli_support_self_tests
from .cli_selftest import run_cli_self_tests


def run_self_tests() -> dict[str, str]:
    results: dict[str, str] = {}
    sample = {
        "manifest_format": "thotharchive.update/v1",
        "project": "thotharchive",
        "project_version": "1.0.0",
        "source_commit": "53ea17f",
        "runtime": {"python": ">=3.10"},
        "dependencies": {"python": ["click>=8.0"], "external": []},
        "files": [{"path": "thoth_cli.py", "size": 3, "sha256": sha256_bytes(b"abc"), "role": "entrypoint"}],
    }
    manifest = parse_manifest(json.dumps(sample))
    assert manifest.files[0].path == "thoth_cli.py"
    for invalid_json in (
        '{"manifest_format":"x","manifest_format":"y"}',
        json.dumps({**sample, "source_commit": "not-a-commit"}),
        json.dumps({**sample, "files": [sample["files"][0], sample["files"][0]]}),
    ):
        try:
            parse_manifest(invalid_json)
        except UpdateError:
            continue
        raise AssertionError("Manifesto inválido foi aceito")
    results["manifest"] = "OK"

    for unsafe in ("../outside.py", "/etc/passwd", "C:/Windows/win.ini", "data/db.sqlite", "src/../secret.py", "src/CON.txt"):
        try:
            normalize_package_path(unsafe)
        except UpdateError:
            continue
        raise AssertionError(f"Caminho inseguro aceito: {unsafe}")
    try:
        from .paths import validate_unique_paths
        validate_unique_paths(["src/Module.py", "src/module.py"])
    except UpdateError:
        pass
    else:
        raise AssertionError("Colisão de caixa foi aceita")
    results["path_policy"] = "OK"

    assert sha256_bytes(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    results["sha256"] = "OK"

    with tempfile.TemporaryDirectory(prefix="thoth-up2-") as temp:
        root = Path(temp)
        (root / "src").mkdir()
        (root / "src" / "sample.py").write_bytes(b"old")
        (root / "data").mkdir()
        try:
            (root / "src" / "redirect").symlink_to(root / "data", target_is_directory=True)
        except (OSError, NotImplementedError):
            pass
        else:
            try:
                from .paths import resolve_package_target
                resolve_package_target(root, "src/redirect/should-not-write.py")
            except UpdateError:
                pass
            else:
                raise AssertionError("Destino com symlink para data/ foi aceito")
        old_hash = sha256_bytes(b"old")
        new_hash = atomic_write_bytes(root, "src/sample.py", b"new", expected_existing_sha256=old_hash)
        assert new_hash == sha256_bytes(b"new")
        try:
            atomic_write_bytes(root, "src/sample.py", b"blocked")
        except UpdateError:
            pass
        else:
            raise AssertionError("Substituição sem hash esperado foi aceita")
        journal = TransactionJournal.create(root, "selftest-001")
        journal.transition("VALIDATED")
        journal.transition("APPLYING")
        journal.transition("APPLIED")
        saved = json.loads(journal.path.read_text(encoding="utf-8"))
        assert saved["state"] == "APPLIED" and len(saved["events"]) == 4
        try:
            journal.transition("CREATED")
        except UpdateError:
            pass
        else:
            raise AssertionError("Transição inválida do journal foi aceita")

    with tempfile.TemporaryDirectory(prefix="thoth-up2-link-") as temp:
        root = Path(temp)
        (root / "data").mkdir()
        try:
            (root / ".thoth-update").symlink_to(root / "data", target_is_directory=True)
        except (OSError, NotImplementedError):
            pass
        else:
            try:
                TransactionJournal.create(root, "symlink-check")
            except UpdateError:
                pass
            else:
                raise AssertionError("Journal aceitou symlink para data/")
    results["file_ops"] = "OK"
    results["journal"] = "OK"
    results.update(run_generator_self_tests())
    results.update(run_applicator_self_tests())
    results.update(run_recovery_self_tests())
    results.update(run_cli_support_self_tests())
    results.update(run_cli_self_tests())
    return results


if __name__ == "__main__":
    for name, status in run_self_tests().items():
        print(f"{name}: {status}")
