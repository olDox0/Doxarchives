# -*- coding: utf-8 -*-
"""Fixtures do cruzamento geográfico: XLSX sintético no layout suposto do CEMPRE Tab_8."""
from pathlib import Path

import openpyxl

from src.houses.geo_cruzamento import ingest, schema


def criar_xlsx(caminho: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tab_8"
    ws.append(["Município", "Divisão", "Unidades locais", "Pessoal total"])
    ws.append(["São Paulo (3550308)", "24", 800, 9000])
    ws.append(["Rio de Janeiro (3304557)", "24", 300, 4000])
    ws.append(["São Paulo (3550308)", "25", 200, 1500])
    wb.save(caminho)
    return caminho


def banco_com_fixture(tmp_path: Path):
    conn = schema.abrir(tmp_path / "c.db")
    ingest.ingerir_cempre(conn, criar_xlsx(tmp_path / "cempre.xlsx"), 2024)
    return conn
