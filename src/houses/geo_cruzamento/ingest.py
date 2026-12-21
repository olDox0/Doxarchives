# -*- coding: utf-8 -*-
"""Ingestão da tabela de municípios do CEMPRE (IBGE), idempotente por SHA-256.

ATENÇÃO: o layout da aba Tab_8 (cabeçalho "Município", colunas Município, Divisão,
Unidades locais, Pessoal total, município com código entre parênteses) é uma suposição
do plano. Confirmar no primeiro download real antes de confiar nos números.
Apenas Tab_8 é lida nesta rodada. As abas de UF (Tab_5 a Tab_7) ficaram fora.
"""
import datetime
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import openpyxl

URL_CEMPRE = "https://ftp.ibge.gov.br/Economia_Cadastro_de_Empresas/"
LICENCA = "sem licença explícita; termo genérico do portal; uso interno com atribuição"
ABA_MUNICIPIO = "Tab_8"
RE_CODIGO = re.compile(r"\((\d{7})\)")


@dataclass(frozen=True)
class IngestaoResultado:
    linhas: int
    ja_existia: bool


def _sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(65536), b""):
            h.update(bloco)
    return h.hexdigest()


def _ler_municipios(caminho: Path):
    """Gera tuplas (codigo_ibge, nome, divisao, unidades, pessoal) da aba Tab_8."""
    wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
    try:
        ws = wb[ABA_MUNICIPIO]
        cabecalho_visto = False
        for row in ws.iter_rows(values_only=True):
            if not cabecalho_visto:
                if row and row[0] and str(row[0]).strip().startswith("Município"):
                    cabecalho_visto = True
                continue
            if not row or row[0] is None or row[1] is None:
                continue
            m = RE_CODIGO.search(str(row[0]))
            if not m:
                continue
            nome = str(row[0])[: m.start()].strip()
            divisao = str(row[1]).strip().split()[0]
            try:
                unidades = int(row[2])
            except (TypeError, ValueError):
                continue
            try:
                pessoal = int(row[3]) if row[3] is not None else None
            except (TypeError, ValueError):
                pessoal = None
            yield (m.group(1), nome, divisao, unidades, pessoal)
    finally:
        wb.close()


def ingerir_cempre(conn, caminho_xlsx, referencia: int) -> IngestaoResultado:
    caminho = Path(caminho_xlsx)
    sha = _sha256(caminho)
    if conn.execute("SELECT 1 FROM fontes WHERE sha256=?", (sha,)).fetchone():
        return IngestaoResultado(linhas=0, ja_existia=True)

    linhas = list(_ler_municipios(caminho))
    agora = datetime.date.today().isoformat()
    with conn:
        cur = conn.execute(
            "INSERT INTO fontes (nome, url, baixado_em, sha256, licenca) VALUES (?, ?, ?, ?, ?)",
            (f"IBGE/CEMPRE ({referencia})", URL_CEMPRE, agora, sha, LICENCA),
        )
        fonte_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO cempre_unidades "
            "(nivel, codigo_ibge, nome, divisao, unidades, pessoal, fonte_id) "
            "VALUES ('municipio', ?, ?, ?, ?, ?, ?)",
            [(cod, nome, div, unid, pes, fonte_id) for cod, nome, div, unid, pes in linhas],
        )
    return IngestaoResultado(linhas=len(linhas), ja_existia=False)
