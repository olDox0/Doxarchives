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



def registrar(chave: str, origem: Path, data: str | None = None, baixar_md5=baixar_texto,
              md5_manual: str | None = None) -> Path:
    """Registra um arquivo já baixado à mão, conferindo o MD5 publicado pela fonte.

    O MD5 de referência é o do .md5 atual do Geofabrik, salvo se `md5_manual` for informado.
    Use `md5_manual` quando o extrato foi atualizado depois do seu download: o .md5 atual
    corresponde à versão mais nova, não à que você baixou. Nesse caso, pegue o .md5 da mesma
    versão no diretório bruto do Geofabrik (raw directory index).

    O arquivo é movido para data/<pasta>/<prefixo>-<data>.osm.pbf. Se o MD5 não bater,
    nada é movido nem registrado.
    """
    if chave not in FONTES:
        raise SystemExit(f"fonte desconhecida: {chave}")
    if not origem.is_file():
        raise SystemExit(f"arquivo não encontrado: {origem}")
    f = FONTES[chave]
    data = data or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    destino = caminho_destino(chave, data)

    if md5_manual:
        md5_publicado = ler_md5_publicado(md5_manual)
        origem_md5 = "informado com --md5"
        # O instalador não consulta a fonte nesse caso: o hash veio de quem executou.
        # Só é "verificado" se o usuário copiou o .md5 da versão na fonte; não há como checar isso aqui.
        md5_fonte = "informado_pelo_usuario"
        md5_verificado = False
    else:
        md5_publicado = ler_md5_publicado(baixar_md5(f["md5_url"]))
        origem_md5 = "md5 atual do Geofabrik"
        md5_fonte = "geofabrik_atual"
        md5_verificado = True
    md5_local = hash_arquivo(origem, "md5")
    if md5_local != md5_publicado:
        raise SystemExit(
            f"[ER] MD5 não confere ({origem_md5}): referência {md5_publicado}, arquivo {md5_local}. "
            "Nada foi registrado. Se o extrato foi atualizado após seu download, use --md5 com o "
            "hash do .md5 da mesma versão (diretório bruto do Geofabrik)."
        )

    if destino.exists() and destino.resolve() != origem.resolve():
        raise SystemExit(f"[ER] já existe {destino}. Remova-o ou use outra data com --data.")
    destino.parent.mkdir(parents=True, exist_ok=True)
    if origem.resolve() != destino.resolve():
        origem.replace(destino)

    registro = {
        "fonte": chave,
        "url": f["url"],
        "arquivo": f"data/{f['pasta']}/{destino.name}",
        "baixado_em_utc": agora_utc(),
        "origem": "registrado_manualmente",
        "bytes": destino.stat().st_size,
        "md5_publicado": md5_publicado,
        "md5_fonte": md5_fonte,
        "md5_verificado": md5_verificado,
        "sha256": hash_arquivo(destino, "sha256"),
        "licenca": f["licenca"],
        "atribuicao": f["atribuicao"],
    }
    gravar_proveniencia(registro)
    print(f"[OK] registrado: {destino}")
    if not md5_verificado:
        print("[AVISO] MD5 de referência informado pelo usuário; não conferido na fonte pelo instalador.")
    print(f"     SHA-256 {registro['sha256']}")
    return destino


def verificar_registros() -> int:
    """Confere, para cada registro, se o arquivo existe e se o SHA-256 ainda bate. Retorna nº de problemas."""
    problemas = 0
    registros = ler_proveniencia()
    if not registros:
        print("Nenhum registro em proveniencia.json.")
        return 0
    for r in registros:
        caminho = DATA.parent / r["arquivo"]
        if not caminho.exists():
            print(f"[ER] ausente: {r['arquivo']}")
            problemas += 1
        elif hash_arquivo(caminho, "sha256") != r["sha256"]:
            print(f"[ER] SHA-256 diferente do registrado: {r['arquivo']}")
            problemas += 1
        else:
            print(f"[OK] {r['arquivo']} confere")
    return problemas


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

    erros += teste_registrar()
    print(f"\n{'OK' if erros == 0 else 'FALHAS: ' + str(erros)}")
    return erros


def teste_registrar() -> int:
    """Testes offline de --registrar e --verificar."""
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
        conteudo = b"extrato de teste"
        md5_certo = hashlib.md5(conteudo).hexdigest()

        # arquivo baixado à mão, fora da pasta de dados
        manual = tmp / "Downloads" / "sudeste-261220.osm.pbf"
        manual.parent.mkdir(parents=True)
        manual.write_bytes(conteudo)

        destino = registrar("osm-sudeste", manual, data="2026-12-20",
                            baixar_md5=lambda u: f"{md5_certo}  sudeste-latest.osm.pbf")
        afirma(destino.exists() and not manual.exists(), "arquivo é movido para data/osm/ com nome datado")
        afirma(destino.name == "sudeste-2026-12-20.osm.pbf", "nome final segue o padrão da fonte")
        reg = ler_proveniencia()
        afirma(len(reg) == 1 and reg[0]["origem"] == "registrado_manualmente" and reg[0]["md5_verificado"],
               "registro marca origem manual e MD5 verificado")
        afirma(reg[0]["arquivo"] == "data/osm/sudeste-2026-12-20.osm.pbf", "caminho do registro é relativo ao projeto")

        afirma(verificar_registros() == 0, "--verificar confere o arquivo registrado")

        # MD5 divergente não move nem registra
        ruim = tmp / "ruim.osm.pbf"
        ruim.write_bytes(b"outro conteudo")
        erro = False
        try:
            registrar("osm-sudeste", ruim, data="2026-12-21",
                      baixar_md5=lambda u: f"{md5_certo}  x")
        except SystemExit:
            erro = True
        afirma(erro and ruim.exists(), "MD5 divergente aborta e mantém o arquivo original")
        afirma(len(ler_proveniencia()) == 1, "MD5 divergente não grava registro")

        # --md5 manual: versão antiga do extrato, com o .md5 da mesma versão
        antigo = tmp / "Downloads" / "sudeste-261220.osm.pbf"
        antigo.write_bytes(b"versao antiga")
        md5_antigo = hashlib.md5(b"versao antiga").hexdigest()
        chamadas_md5 = []

        def md5_nao_deve_ser_usado(u):
            chamadas_md5.append(u)
            return "f" * 32 + "  latest"

        destino_antigo = registrar("osm-sudeste", antigo, data="2026-12-19",
                                   baixar_md5=md5_nao_deve_ser_usado, md5_manual=f"{md5_antigo}  sudeste-261220.osm.pbf")
        afirma(destino_antigo.exists() and not chamadas_md5,
               "--md5 é usado no lugar do .md5 atual, sem consultar o Geofabrik")
        afirma(ler_proveniencia()[-1]["md5_publicado"] == md5_antigo,
               "registro guarda o MD5 informado com --md5")
        afirma(ler_proveniencia()[-1]["md5_verificado"] is False
               and ler_proveniencia()[-1]["md5_fonte"] == "informado_pelo_usuario",
               "registro com --md5 não marca o MD5 como verificado na fonte")
        afirma(ler_proveniencia()[0]["md5_fonte"] == "geofabrik_atual" and ler_proveniencia()[0]["md5_verificado"],
               "registro sem --md5 marca o MD5 como verificado na fonte")

        erro_manual = False
        extra = tmp / "Downloads" / "outro.osm.pbf"
        extra.write_bytes(b"outro")
        try:
            registrar("osm-sudeste", extra, data="2026-12-18", md5_manual="0" * 32)
        except SystemExit:
            erro_manual = True
        afirma(erro_manual and extra.exists(), "--md5 divergente aborta e mantém o arquivo")

        # adulteração depois do registro é detectada
        destino.write_bytes(b"alterado")
        afirma(verificar_registros() == 1, "--verificar detecta arquivo alterado após o registro")

        destino.unlink()
        afirma(verificar_registros() == 1, "--verificar detecta arquivo ausente")
    finally:
        DATA, PROVENIENCIA = original
        shutil.rmtree(tmp, ignore_errors=True)
    return erros


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Instala as fontes de dados do protótipo.")
    ap.add_argument("fonte", nargs="?", choices=list(FONTES))
    ap.add_argument("--forcar", action="store_true", help="baixa mesmo se já existir")
    ap.add_argument("--listar", action="store_true")
    ap.add_argument("--registrar", metavar="ARQUIVO", help="registra um .osm.pbf já baixado à mão")
    ap.add_argument("--data", metavar="AAAA-MM-DD", help="data do nome final ao registrar (padrão: hoje)")
    ap.add_argument("--md5", metavar="HASH", help="MD5 de referência da mesma versão (use com --registrar)")
    ap.add_argument("--verificar", action="store_true", help="confere os registros existentes (presença e SHA-256)")
    ap.add_argument("--teste", action="store_true")
    args = ap.parse_args(argv)

    if args.teste:
        return teste()
    if args.listar:
        listar()
        return 0
    if args.verificar:
        return 1 if verificar_registros() else 0
    if args.registrar:
        if not args.fonte:
            ap.error("informe a fonte junto de --registrar (ex.: osm-sudeste)")
        registrar(args.fonte, Path(args.registrar), data=args.data, md5_manual=args.md5)
        return 0
    if not args.fonte:
        ap.error("informe a fonte (ex.: osm-sudeste), ou use --listar ou --teste")
    instalar(args.fonte, forcar=args.forcar)
    return 0


if __name__ == "__main__":
    sys.exit(main())
