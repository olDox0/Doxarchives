# -*- coding: utf-8 -*-
"""Consulta de unidades locais por município. Hoje só SP (código IBGE começa com 35)."""
from dataclasses import dataclass, field

from . import termos

UF_CODIGO = {"SP": "35", "35": "35"}


class UFNaoSuportada(Exception):
    """UF fora do protótipo."""


class BancoVazio(Exception):
    """Banco sem ingestão. Rodar a ingestão antes de consultar."""


@dataclass(frozen=True)
class ResultadoConsulta:
    total: int
    itens: list = field(default_factory=list)  # [(nome do município, unidades)]
    apenas_capitais: bool = True  # CEMPRE publica só municípios das capitais
    fonte: str = ""


def contar_por_municipio(conn, termo: str, uf: str, top: int) -> ResultadoConsulta:
    prefixo = UF_CODIGO.get(str(uf).strip().upper())
    if prefixo is None:
        raise UFNaoSuportada(f"UF '{uf}' ainda não suportada no protótipo; use SP")
    if conn.execute("SELECT 1 FROM cempre_unidades LIMIT 1").fetchone() is None:
        raise BancoVazio("banco de cruzamento vazio; rode a ingestão do CEMPRE antes")

    divisoes = termos.divisoes_para_termo(termo)
    marcas = ",".join("?" * len(divisoes))
    linhas = conn.execute(
        f"SELECT nome, SUM(unidades) AS u FROM cempre_unidades "
        f"WHERE nivel='municipio' AND codigo_ibge LIKE ? AND divisao IN ({marcas}) "
        f"GROUP BY codigo_ibge, nome ORDER BY u DESC, nome",
        (f"{prefixo}%", *divisoes),
    ).fetchall()

    total = sum(u for _, u in linhas)
    fonte_row = conn.execute("SELECT nome, licenca FROM fontes ORDER BY id DESC LIMIT 1").fetchone()
    fonte = f"{fonte_row[0]}; {fonte_row[1]}" if fonte_row else "fonte não registrada"
    return ResultadoConsulta(
        total=total,
        itens=[(nome, int(u)) for nome, u in linhas[:top]],
        apenas_capitais=True,
        fonte=fonte,
    )
