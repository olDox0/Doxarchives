# -*- coding: utf-8 -*-
"""Subcomando `thoth geo TERMO --uf SP` do cruzamento geográfico (protótipo)."""
import os
import sys
from pathlib import Path

import click

from . import consulta, schema, termos

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DB_PADRAO = PROJECT_ROOT / "data" / "geo" / "cruzamento.db"


@click.command("geo")
@click.argument("termo")
@click.option("--uf", default="SP", show_default=True, help="Hoje só SP.")
@click.option("--top", default=10, show_default=True, type=int, help="Quantos municípios listar.")
def geo(termo, uf, top):
    """Conta unidades locais por município a partir do CEMPRE/IBGE (dados agregados)."""
    caminho = Path(os.environ.get("THOTH_GEO_DB", DB_PADRAO))
    try:
        conn = schema.abrir(caminho)
        resultado = consulta.contar_por_municipio(conn, termo, uf, top)
        divisoes = termos.divisoes_para_termo(termo)
    except (termos.TermoDesconhecido, consulta.UFNaoSuportada, consulta.BancoVazio) as e:
        click.echo(f"Erro: {e}", err=True)
        sys.exit(1)

    click.echo(
        f"{termo} · {uf.upper()} · CNAE {'/'.join(divisoes)} · "
        f"{resultado.total} unidades locais"
    )
    click.echo(f"{'Município':<24}{'Unidades':>10}")
    for nome, unidades in resultado.itens:
        click.echo(f"{nome:<24}{unidades:>10}")
    if resultado.apenas_capitais:
        click.echo("Apenas capitais são publicadas no CEMPRE; outros municípios de SP não aparecem.")
    click.echo(f"Fonte: {resultado.fonte}")
