# -*- coding: utf-8 -*-
# globe_prototype/tools/fetch_fontes.py
"""
Instalador das fontes de dados externas usadas pelo protótipo (não versionadas).

Para cada fonte: baixa o arquivo para data/<fonte>/<nome-com-data>, confere o MD5 publicado
pela própria fonte (quando houver), calcula SHA-256 e registra a proveniência em
data/proveniencia.json (fonte, URL, data do download, hashes, licença).

Fontes disponíveis:
  osm-sudeste   extrato OpenStreetMap da região Sudeste (Geofabrik). Licença ODbL.

Uso:
  python tools/fetch_fontes.py osm-sudeste            baixa (pula se já existe e confere)
  python tools/fetch_fontes.py osm-sudeste --forcar   baixa de novo
  python tools/fetch_fontes.py --listar               mostra fontes e registros existentes
  python tools/fetch_fontes.py --teste                testes offline (não baixa nada)

Observação: o download é grande (centenas de MB). Requer acesso a download.geofabrik.de.
"""
import argparse
import hashlib
import json
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
PROVENIENCIA = DATA / "proveniencia.json"

FONTES = {
    "osm-sudeste": {
        "url": "https://download.geofabrik.de/south-america/brazil/sudeste-latest.osm.pbf",
        "md5_url": "https://download.geofabrik.de/south-america/brazil/sudeste-latest.osm.pbf.md5",
        "pasta": "osm",
        "prefixo": "sudeste",
        "licenca": "ODbL 1.0",
        "atribuicao": "© colaboradores do OpenStreetMap; extrato via Geofabrik",
    },
}


def agora_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hash_arquivo(caminho: Path, algoritmo: str) -> str:
    h = hashlib.new(algoritmo)
    with caminho.open("rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def ler_md5_publicado(texto: str) -> str:
    """O .md5 do Geofabrik tem o formato '<hash>  <arquivo>'. Retorna só o hash."""
    return texto.strip().split()[0].lower()


def baixar_arquivo(url: str, destino: Path) -> None:
    """Baixa url para destino de forma atômica (arquivo temporário e depois renomeia)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destino.parent, delete=False, suffix=".part") as tmp:
        with urllib.request.urlopen(url, timeout=60) as resp:
            for bloco in iter(lambda: resp.read(1024 * 1024), b""):
                tmp.write(bloco)
    Path(tmp.name).replace(destino)


def baixar_texto(url: str) -> str:
    with urllib.request.urlopen(url, timeout=60) as resp:
        return resp.read().decode("utf-8")


def ler_proveniencia() -> list:
    if not PROVENIENCIA.exists():
        return []
    return json.loads(PROVENIENCIA.read_text(encoding="utf-8"))


def gravar_proveniencia(registro: dict) -> None:
    """Substitui o registro do mesmo arquivo, ou acrescenta um novo."""
    registros = [r for r in ler_proveniencia() if r["arquivo"] != registro["arquivo"]]
    registros.append(registro)
    PROVENIENCIA.parent.mkdir(parents=True, exist_ok=True)
    PROVENIENCIA.write_text(json.dumps(registros, ensure_ascii=False, indent=2), encoding="utf-8")


def caminho_destino(chave: str, data: str) -> Path:
    f = FONTES[chave]
    return DATA / f["pasta"] / f"{f['prefixo']}-{data}.osm.pbf"


def instalar(chave: str, forcar: bool = False, baixar=baixar_arquivo, baixar_md5=baixar_texto,
             hoje: str | None = None) -> Path:
    """Instala a fonte. Retorna o caminho do arquivo. `baixar` e `baixar_md5` são injetáveis nos testes."""
    if chave not in FONTES:
        raise SystemExit(f"fonte desconhecida: {chave}. Disponíveis: {', '.join(FONTES)}")
    f = FONTES[chave]
    data = hoje or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    destino = caminho_destino(chave, data)

    if destino.exists() and not forcar:
        print(f"[OK] já instalado: {destino} (use --forcar para baixar de novo)")
        return destino

    md5_publicado = ler_md5_publicado(baixar_md5(f["md5_url"]))
    print(f"[..] baixando {f['url']}")
    baixar(f["url"], destino)

    md5_local = hash_arquivo(destino, "md5")
    if md5_local != md5_publicado:
        destino.unlink(missing_ok=True)
        raise SystemExit(f"[ER] MD5 não confere: publicado {md5_publicado}, local {md5_local}. Arquivo removido.")

    registro = {
        "fonte": chave,
        "url": f["url"],
        "arquivo": f"data/{f['pasta']}/{destino.name}",
        "baixado_em_utc": agora_utc(),
        "bytes": destino.stat().st_size,
        "md5_publicado": md5_publicado,
        "md5_verificado": True,
        "sha256": hash_arquivo(destino, "sha256"),
        "licenca": f["licenca"],
        "atribuicao": f["atribuicao"],
    }
    gravar_proveniencia(registro)
    print(f"[OK] instalado: {destino}")
    print(f"     SHA-256 {registro['sha256']}")
    return destino


def listar() -> None:
    print("Fontes disponíveis:")
    for chave, f in FONTES.items():
        print(f"  {chave}: {f['url']} ({f['licenca']})")
    registros = ler_proveniencia()
    print(f"\nRegistros em {PROVENIENCIA.name}: {len(registros)}")
    for r in registros:
        print(f"  {r['arquivo']} baixado em {r['baixado_em_utc']} md5_verificado={r['md5_verificado']}")


# ---------------- testes (offline) ----------------
def teste() -> int:
    import shutil

    erros = 0

    def afirma(cond: bool, msg: str):
        nonlocal erros
        print(f"[{'OK' if cond else 'FALHA'}] {msg}")
        if not cond:
            erros += 1

    global DATA, PROVENIENCIA
    original = (DATA, PROVENIENCIA)
    tmp = Path(tempfile.mkdtemp())
    DATA, PROVENIENCIA = tmp / "data", tmp / "data" / "proveniencia.json"
    try:
        afirma(ler_md5_publicado("ABCDEF0123  sudeste-latest.osm.pbf\n") == "abcdef0123",
               "lê o MD5 do formato 'hash  arquivo' e normaliza para minúsculas")

        conteudo = b"conteudo de teste"
        arq = tmp / "x.bin"
        arq.write_bytes(conteudo)
        afirma(hash_arquivo(arq, "md5") == hashlib.md5(conteudo).hexdigest(), "MD5 do arquivo confere")
        afirma(hash_arquivo(arq, "sha256") == hashlib.sha256(conteudo).hexdigest(), "SHA-256 do arquivo confere")

        def baixar_falso(url, destino):
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(conteudo)

        md5_certo = hashlib.md5(conteudo).hexdigest()
        md5_errado = "0" * 32

        chamadas = []

        def baixar_contado(url, destino):
            chamadas.append(url)
            baixar_falso(url, destino)

        d1 = instalar("osm-sudeste", baixar=baixar_contado, baixar_md5=lambda u: f"{md5_certo}  x",
                      hoje="2026-12-21")
        afirma(d1.exists() and d1.name == "sudeste-2026-12-21.osm.pbf", "instala com nome datado em data/osm/")
        afirma(len(chamadas) == 1, "primeira instalação baixa uma vez")

        instalar("osm-sudeste", baixar=baixar_contado, baixar_md5=lambda u: f"{md5_certo}  x",
                 hoje="2026-12-21")
        afirma(len(chamadas) == 1, "segunda execução pula o download quando o arquivo já existe")

        reg = ler_proveniencia()
        afirma(len(reg) == 1 and reg[0]["md5_verificado"] is True and reg[0]["licenca"] == "ODbL 1.0",
               "proveniência registra MD5 verificado e licença")
        afirma(reg[0]["sha256"] == hashlib.sha256(conteudo).hexdigest(), "proveniência registra SHA-256")

        erro = False
        try:
            instalar("osm-sudeste", forcar=True, baixar=baixar_contado,
                     baixar_md5=lambda u: f"{md5_errado}  x", hoje="2026-12-22")
        except SystemExit:
            erro = True
        afirma(erro, "MD5 divergente aborta a instalação")
        afirma(not caminho_destino("osm-sudeste", "2026-12-22").exists(),
               "arquivo com MD5 divergente é removido")
        afirma(len(ler_proveniencia()) == 1, "registro de proveniência não é gravado em caso de erro")
    finally:
        DATA, PROVENIENCIA = original
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{'OK' if erros == 0 else 'FALHAS: ' + str(erros)}")
    return erros


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Instala as fontes de dados do protótipo.")
    ap.add_argument("fonte", nargs="?", choices=list(FONTES))
    ap.add_argument("--forcar", action="store_true", help="baixa mesmo se já existir")
    ap.add_argument("--listar", action="store_true")
    ap.add_argument("--teste", action="store_true")
    args = ap.parse_args(argv)

    if args.teste:
        return teste()
    if args.listar:
        listar()
        return 0
    if not args.fonte:
        ap.error("informe a fonte (ex.: osm-sudeste), ou use --listar ou --teste")
    instalar(args.fonte, forcar=args.forcar)
    return 0


if __name__ == "__main__":
    sys.exit(main())
