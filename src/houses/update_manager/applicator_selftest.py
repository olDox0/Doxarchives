"""Autotestes UP-4: validação e aplicação apenas em árvores temporárias."""
from __future__ import annotations

import hashlib
import json
import tempfile
import zipfile
from pathlib import Path

from .applicator import apply_update_package, validate_update_package, _version_tuple, _compare_versions, _satisfies_version
from .errors import UpdateError
from .paths import resolve_package_target


def _zip(path: Path, files: dict[str, bytes], *, manifest_override: dict | None = None) -> None:
    entries = []
    for relative, content in files.items():
        entries.append({
            "path": relative,
            "size": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "role": "python_source",
        })
    manifest = manifest_override or {
        "manifest_format": "thotharchive.update/v1",
        "project": "thotharchive",
        "project_version": "2.0.0",
        "source_commit": "1234567890abcdef1234567890abcdef12345678",
        "runtime": {"python": ">=3.10"},
        "dependencies": {"python": [], "external": ["WebView2"]},
        "files": entries,
    }
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        for relative, content in files.items():
            archive.writestr(f"payload/{relative}", content)


def run_applicator_self_tests() -> dict[str, str]:
    with tempfile.TemporaryDirectory(prefix="thoth-up4-") as temp:
        base = Path(temp)
        root = base / "project"
        root.mkdir()
        (root / "pyproject.toml").write_text(
            '[project]\nname = "thotharchive"\nversion = "1.0.0"\n',
            encoding="utf-8",
        )
        (root / "src").mkdir()
        (root / "src" / "existing.py").write_bytes(b"old source")
        files = {
            "src/existing.py": b"new source",
            "src/new_module.py": b"NEW = True\n",
        }
        package = base / "valid.zip"
        _zip(package, files)

        try:
            validate_update_package(package, root)
        except UpdateError as exc:
            assert exc.code == "E_CONFLICT"
        else:
            raise AssertionError("Conflito de arquivo existente não foi detectado")

        plan = validate_update_package(package, root, replace_existing=True)
        assert plan["valid"] is True
        assert plan["create_count"] == 1 and plan["replace_count"] == 1
        assert not (root / ".thoth-update").exists(), "Preflight não pode gravar no projeto"

        result = apply_update_package(package, root, replace_existing=True)
        assert result["applied"] is True and result["state"] == "APPLIED"
        assert (root / "src" / "existing.py").read_bytes() == b"new source"
        assert (root / "src" / "new_module.py").read_bytes() == b"NEW = True\n"
        backup = Path(result["backup_directory"]) / "src" / "existing.py"
        assert backup.read_bytes() == b"old source"
        journal = json.loads(Path(result["journal"]).read_text(encoding="utf-8"))
        assert journal["state"] == "APPLIED"
        assert journal["metadata"]["previous_version"] == "1.0.0"
        assert journal["metadata"]["applied_version"] == "2.0.0"

        same = validate_update_package(package, root, replace_existing=True)
        assert same["unchanged_count"] == 2

        # Arquivos locais que diferem apenas por caixa também são conflitos
        # em instalações Windows, mesmo quando o autoteste roda em POSIX.
        case_root = base / "case-project"
        case_root.mkdir()
        (case_root / "pyproject.toml").write_text(
            '[project]\nname = "thotharchive"\nversion = "1.0.0"\n',
            encoding="utf-8",
        )
        (case_root / "src").mkdir()
        (case_root / "src" / "EXISTING.PY").write_bytes(b"local")
        case_package = base / "case.zip"
        _zip(case_package, {"src/existing.py": b"package"})
        try:
            validate_update_package(case_package, case_root, replace_existing=True)
        except UpdateError as exc:
            assert exc.code == "E_CONFLICT"
        else:
            raise AssertionError("Colisão de nome por caixa não foi detectada")

    with tempfile.TemporaryDirectory(prefix="thoth-up4-invalid-") as temp:
        base = Path(temp)
        root = base / "project"
        root.mkdir()
        (root / "pyproject.toml").write_text(
            '[project]\nname = "thotharchive"\nversion = "1.0.0"\n',
            encoding="utf-8",
        )
        package = base / "bad.zip"
        _zip(package, {"src/a.py": b"ok"})
        # Rebuild a ZIP whose payload is not listed in the manifest.
        with zipfile.ZipFile(package, "a") as archive:
            archive.writestr("payload/src/extra.py", b"extra")
        try:
            validate_update_package(package, root)
        except UpdateError as exc:
            assert exc.code == "E_MANIFEST"
        else:
            raise AssertionError("Entrada ZIP não listada no manifesto foi aceita")

        files = {"src/a.py": b"payload"}
        entries = [{
            "path": "src/a.py", "size": len(files["src/a.py"]),
            "sha256": "0" * 64, "role": "python_source",
        }]
        bad_hash_manifest = {
            "manifest_format": "thotharchive.update/v1",
            "project": "thotharchive", "project_version": "2.0.0",
            "source_commit": "1234567890abcdef1234567890abcdef12345678",
            "runtime": {"python": ">=3.10"},
            "dependencies": {"python": [], "external": []}, "files": entries,
        }
        bad_hash = base / "bad-hash.zip"
        _zip(bad_hash, files, manifest_override=bad_hash_manifest)
        try:
            validate_update_package(bad_hash, root)
        except UpdateError as exc:
            assert exc.code == "E_HASH"
        else:
            raise AssertionError("Hash divergente foi aceito")

        incompatible_manifest = {
            **bad_hash_manifest,
            "runtime": {"python": ">=99.0"},
            "files": [{
                "path": "src/a.py", "size": len(files["src/a.py"]),
                "sha256": hashlib.sha256(files["src/a.py"]).hexdigest(),
                "role": "python_source",
            }],
        }
        incompatible = base / "incompatible.zip"
        _zip(incompatible, files, manifest_override=incompatible_manifest)
        try:
            validate_update_package(incompatible, root)
        except UpdateError as exc:
            assert exc.code == "E_COMPATIBILITY"
        else:
            raise AssertionError("Runtime Python incompatível foi aceito")

        protected_manifest = {
            **incompatible_manifest,
            "runtime": {"python": ">=3.10"},
            "files": [{
                "path": "data/private.db", "size": len(files["src/a.py"]),
                "sha256": hashlib.sha256(files["src/a.py"]).hexdigest(),
                "role": "database",
            }],
        }
        protected = base / "protected.zip"
        _zip(protected, {"data/private.db": files["src/a.py"]}, manifest_override=protected_manifest)
        try:
            validate_update_package(protected, root)
        except UpdateError as exc:
            assert exc.code == "E_PROTECTED"
        else:
            raise AssertionError("Destino protegido foi aceito")

    # A allowlist do aplicador é independente do gerador oficial.
    with tempfile.TemporaryDirectory(prefix="thoth-up4-allowlist-") as temp:
        base = Path(temp)
        root = base / "project"
        root.mkdir()
        (root / "pyproject.toml").write_text(
            '[project]\nname = "thotharchive"\nversion = "1.0.0"\n',
            encoding="utf-8",
        )
        invalid_paths = (
            ("src/houses/benzaiten_gui/frontend/__init__.py", "E_PATH"),
            ("src/native/module.dll", "E_PROTECTED"),
            ("src/native/program.exe", "E_PROTECTED"),
            ("src/native/module.png", "E_PATH"),
            ("utils/helper.c", "E_PATH"),
            ("thirdparty/helper.h", "E_PATH"),
        )
        for index, (relative, expected_code) in enumerate(invalid_paths):
            candidate = base / f"invalid-{index}.zip"
            _zip(candidate, {relative: b"not-authorized"})
            try:
                validate_update_package(candidate, root)
            except UpdateError as exc:
                assert exc.code == expected_code, (relative, exc.code)
            else:
                raise AssertionError(f"Caminho fora da política foi aceito: {relative}")

    with tempfile.TemporaryDirectory(prefix="thoth-up4-root-policy-") as temp:
        base = Path(temp)
        root = base / "project"
        root.mkdir()
        (root / "pyproject.toml").write_text(
            '[project]\nname = "thotharchive"\nversion = "1.0.0"\n',
            encoding="utf-8",
        )
        root_package = base / "root-file.zip"
        _zip(root_package, {"thoth_cli.py": b"# packaged entrypoint\n"})
        root_plan = validate_update_package(root_package, root)
        assert root_plan["valid"] is True and root_plan["create_count"] == 1
        try:
            resolve_package_target(root, "src/native/module.png")
        except UpdateError as exc:
            assert exc.code == "E_PATH"
        else:
            raise AssertionError("Resolvedor aceitou extensão fora da allowlist")

    assert _version_tuple("1.0") == _version_tuple("1.0.0")
    assert _compare_versions(_version_tuple("1.0"), _version_tuple("1.0.0")) == 0
    assert _satisfies_version("1.0.0", ">=1.0")
    assert _satisfies_version("1.4.9", "~=1.4.0")
    assert not _satisfies_version("1.5.0", "~=1.4.0")
    assert _satisfies_version("1.9.0", "~=1.4")
    assert not _satisfies_version("2.0.0", "~=1.4")
    assert _satisfies_version("1.0.4", "==1.0.*")
    assert not _satisfies_version("1.1.0", "==1.0.*")

    return {
        "zip_manifest_hash": "OK",
        "preflight_conflicts": "OK",
        "apply_and_journal": "OK",
        "backup_snapshot": "OK",
        "unchanged_files": "OK",
        "reject_unlisted_entry": "OK",
        "reject_hash_mismatch": "OK",
        "reject_python_mismatch": "OK",
        "reject_protected_target": "OK",
        "preflight_read_only": "OK",
        "shared_path_allowlist": "OK",
        "numeric_version_semantics": "OK",
    }

if __name__ == "__main__":
    for name, status in run_applicator_self_tests().items():
        print(f"{name}: {status}")
