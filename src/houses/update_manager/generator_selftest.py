"""Autotestes UP-3 em repositório Git sintético e diretório temporário."""
from __future__ import annotations
import json, subprocess, tempfile, zipfile
from pathlib import Path
from .generator import generate_update_package


def _run(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def run_generator_self_tests() -> dict[str, str]:
    with tempfile.TemporaryDirectory(prefix="thoth-up3-") as temp:
        base = Path(temp)
        root = base / "project"
        root.mkdir()
        fixtures = {
            "pyproject.toml": '[project]\nname="thotharchive"\nversion="9.8.7"\nrequires-python=">=3.10"\ndependencies=["click>=8.0"]\n',
            "thoth_cli.py": "print('cli')\n",
            "requirements.txt": "click>=8.0\n",
            "metalcraft.toml": "[project]\nname='native'\n",
            "src/module.py": "VALUE = 42\n",
            "src/native/kernel.c": "int kernel(void) { return 42; }\n",
            "src/native/include/kernel.h": "int kernel(void);\n",
            "src/houses/benzaiten_gui/frontend/__init__.py": "",
            "src/houses/benzaiten_gui/frontend/partials/__init__.py": "",
            "src/houses/benzaiten_gui/frontend/scripts/__init__.py": "",
            "src/houses/benzaiten_gui/frontend/styles/__init__.py": "",
            "src/houses/benzaiten_gui/frontend/unapproved_module.py": "SHOULD NOT PACKAGE",
            "src/houses/benzaiten_gui/frontend/index.html": "<html></html>\n",
            "src/houses/benzaiten_gui/frontend/app.js": "console.log('ok')\n",
            "src/houses/benzaiten_gui/frontend/_preview.html": "preview\n",
            "src/houses/benzaiten_gui/frontend/style.css": "body {}\n",
            "src/houses/benzaiten_gui/frontend/image.png": "not-a-real-image",
            "src/__pycache__/bad.pyc": "cache",
            "utils/helper.py": "def helper(): return 1\n",
            "thirdparty/installer.py": "def install(): pass\n",
            "data/thoth.db": "DO NOT PACKAGE",
            "tests/test_sample.py": "DO NOT PACKAGE",
            "autopilot.py": "DO NOT PACKAGE",
            "main.py": "DO NOT PACKAGE",
        }
        for relative, content in fixtures.items():
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        _run(root, "init", "-q")
        _run(root, "add", "-A")
        _run(root, "-c", "user.name=UP3 Test", "-c", "user.email=up3@example.invalid", "commit", "-qm", "fixture")
        out = base / "output"
        out.mkdir()
        first = generate_update_package(root, out / "first.zip")
        second = generate_update_package(root, out / "second.zip")
        assert first["archive_sha256"] == second["archive_sha256"]
        assert first["project_version"] == "9.8.7"
        assert first["file_count"] == 16, first["files"]
        with zipfile.ZipFile(out / "first.zip") as archive:
            names = set(archive.namelist())
            assert "manifest.json" in names
            assert "payload/data/thoth.db" not in names
            assert "payload/src/houses/benzaiten_gui/frontend/_preview.html" not in names
            assert "payload/src/houses/benzaiten_gui/frontend/unapproved_module.py" not in names
            assert "payload/src/houses/benzaiten_gui/frontend/index.html" in names
            for package_marker in (
                "frontend/__init__.py",
                "frontend/partials/__init__.py",
                "frontend/scripts/__init__.py",
                "frontend/styles/__init__.py",
            ):
                assert f"payload/src/houses/benzaiten_gui/{package_marker}" in names
            manifest = json.loads(archive.read("manifest.json"))
            assert manifest["project_version"] == "9.8.7"
            manifest_roles = {item["path"]: item["role"] for item in manifest["files"]}
            for package_marker in (
                "src/houses/benzaiten_gui/frontend/__init__.py",
                "src/houses/benzaiten_gui/frontend/partials/__init__.py",
                "src/houses/benzaiten_gui/frontend/scripts/__init__.py",
                "src/houses/benzaiten_gui/frontend/styles/__init__.py",
            ):
                assert manifest_roles[package_marker] == "python_source"
        report = json.loads((out / "first.report.json").read_text(encoding="utf-8"))
        assert report["archive_sha256"] == first["archive_sha256"]
        assert any(x["path"].endswith("_preview.html") for x in report["excluded_files"])
    return {"generator": "OK", "reproducibility": "OK", "exclusions": "OK", "report": "OK"}


if __name__ == "__main__":
    for name, status in run_generator_self_tests().items():
        print(f"{name}: {status}")
