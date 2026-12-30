# -*- coding: utf-8 -*-
"""Thotharchive — Instalador Soberano."""

import os
import sys
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / "venv"

PYTHON = VENV / (
    "Scripts/python.exe" if os.name == "nt" else "bin/python"
)


def run(*args):
    subprocess.run(
        [str(arg) for arg in args],
        cwd=ROOT,
        check=True,
    )


def main():
    print("=== THOTHARCHIVE: INSTALADOR SOBERANO ===")

    if sys.version_info < (3, 10):
        raise SystemExit("Python 3.10+ obrigatório.")

    if not (ROOT / "pyproject.toml").is_file():
        raise SystemExit("pyproject.toml não encontrado.")

    print("\n[1/4] Verificando ambiente virtual...")

    if not PYTHON.exists():
        run(sys.executable, "-m", "venv", VENV)

    print("\n[2/4] Preparando ferramentas de build...")

    run(
        PYTHON, "-m", "pip", "install",
        "--upgrade", "pip", "setuptools", "wheel"
    )

    print("\n[3/4] Instalando Thotharchive...")

    run(PYTHON, "-m", "pip", "install", "-e", ROOT)

    print("\n[4/4] Verificando CLI...")

    cli = VENV / (
        "Scripts/thoth.exe" if os.name == "nt" else "bin/thoth"
    )

    run(cli, "--help")

    print("\n=== INSTALAÇÃO CONCLUÍDA ===")
    print("Comandos disponíveis: thoth e thotharch")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print(f"\n[ERRO] Instalação interrompida: {exc}")
        sys.exit(exc.returncode)
