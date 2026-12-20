# -*- coding: utf-8 -*-
# globe_prototype/tests/check_thirdparty.py
"""Confere os hashes e licenças dos terceiros listados em thirdparty.toml."""
import hashlib
import sys
import tomllib
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verificar() -> int:
    manifest = tomllib.loads((BASE / "thirdparty.toml").read_text(encoding="utf-8"))
    erros = 0
    for dep in manifest["dependency"]:
        nome = dep["name"]
        arquivo = BASE / dep["file"]
        if not arquivo.exists():
            print(f"[ER] {nome}: arquivo ausente: {dep['file']}")
            erros += 1
            continue
        if sha256(arquivo) != dep["sha256"]:
            print(f"[ER] {nome}: hash diferente do manifesto")
            erros += 1
        else:
            print(f"[OK] {nome} {dep['version']}: hash confere")
        licenca = BASE / dep["license_file"]
        if not licenca.exists():
            print(f"[ER] {nome}: licença ausente: {dep['license_file']}")
            erros += 1
    return erros


if __name__ == "__main__":
    print("[TESTE] Verificando terceiros do protótipo globo...")
    assert sys.version_info >= (3, 11), "[ER] requer Python 3.11+ (tomllib)"
    total = verificar()
    assert total == 0, f"[ER] {total} problema(s) encontrado(s)"
    print("[OK] Todos os terceiros conferem.")
