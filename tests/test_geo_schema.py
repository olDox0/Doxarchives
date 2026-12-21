# -*- coding: utf-8 -*-
from src.houses.geo_cruzamento import schema


def test_abrir_cria_tabelas(tmp_path):
    conn = schema.abrir(tmp_path / "c.db")
    tabelas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"fontes", "municipios", "cnae", "cempre_unidades"} <= tabelas
