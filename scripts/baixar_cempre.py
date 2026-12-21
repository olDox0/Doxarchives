# -*- coding: utf-8 -*-
"""Baixa a tabela do CEMPRE (IBGE) para data/geo/ e mostra o SHA-256.

Uso:
  python scripts/baixar_cempre.py [ANO]      (padrão: 2024)

Procura no índice do FTP do IBGE um arquivo .xlsx (ou .zip com .xlsx) do ano pedido,
no diretório raiz ou em um subdiretório com o ano no nome.
"""
import hashlib
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

BASE = "https://ftp.ibge.gov.br/Economia_Cadastro_de_Empresas/"
DESTINO = Path(__file__).resolve().parents[1] / "data" / "geo"
RE_HREF = re.compile(r'href="([^"?#]+)"')


def listar(url: str) -> list:
    with urllib.request.urlopen(url, timeout=60) as r:
        html = r.read().decode("utf-8", "replace")
    return RE_HREF.findall(html)


def achar_arquivo(ano: str) -> str | None:
    def pick(url, itens):
        xlsx = [h for h in itens if ano in h and h.lower().endswith(".xlsx")]
        zips = [h for h in itens if ano in h and h.lower().endswith(".zip")]
        return (url + xlsx[0]) if xlsx else ((url + zips[0]) if zips else None)

    achado = pick(BASE, listar(BASE))
    if achado:
        return achado
    for sub in listar(BASE):
        if sub.endswith("/") and ano in sub:
            achado = pick(BASE + sub, listar(BASE + sub))
            if achado:
                return achado
    return None


def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(65536), b""):
            h.update(bloco)
    return h.hexdigest()


def main():
    ano = sys.argv[1] if len(sys.argv) > 1 else "2024"
    url = achar_arquivo(ano)
    if url is None:
        sys.exit(f"Nenhum arquivo do CEMPRE de {ano} encontrado em {BASE}. Confira o índice manualmente.")

    DESTINO.mkdir(parents=True, exist_ok=True)
    nome = url.rsplit("/", 1)[-1]
    alvo = DESTINO / nome
    print(f"Baixando {url}")
    urllib.request.urlretrieve(url, alvo)

    if alvo.suffix.lower() == ".zip":
        with zipfile.ZipFile(alvo) as z:
            xlsx = [n for n in z.namelist() if n.lower().endswith(".xlsx")]
            if not xlsx:
                sys.exit(f"O zip {alvo} não contém .xlsx.")
            z.extract(xlsx[0], DESTINO)
            alvo = DESTINO / xlsx[0]

    print(f"Arquivo: {alvo}")
    print(f"SHA-256: {sha256(alvo)}")
    print("Próximo passo: conferir a aba Tab_8 com o comando do passo 2.")


if __name__ == "__main__":
    main()
