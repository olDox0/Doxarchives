# -*- coding: utf-8 -*-
import pytest

from src.houses.geo_cruzamento import consulta, schema
from tests.geo_fixtures import banco_com_fixture


def test_conta_sao_paulo_para_metalurgia(tmp_path):
    conn = banco_com_fixture(tmp_path)
    r = consulta.contar_por_municipio(conn, "metalurgia", "SP", top=10)
    assert r.total == 800
    assert r.itens == [("São Paulo", 800)]


def test_filtra_por_uf_e_nao_traz_rio(tmp_path):
    conn = banco_com_fixture(tmp_path)
    r = consulta.contar_por_municipio(conn, "metalurgia", "SP", top=10)
    assert "Rio de Janeiro" not in [n for n, _ in r.itens]


def test_aviso_de_apenas_capitais(tmp_path):
    conn = banco_com_fixture(tmp_path)
    r = consulta.contar_por_municipio(conn, "metalurgia", "SP", top=10)
    assert r.apenas_capitais is True
    assert "IBGE/CEMPRE (2024)" in r.fonte


def test_uf_fora_de_sp_levanta_erro(tmp_path):
    conn = banco_com_fixture(tmp_path)
    with pytest.raises(consulta.UFNaoSuportada):
        consulta.contar_por_municipio(conn, "metalurgia", "RJ", top=10)


def test_banco_vazio_levanta_erro(tmp_path):
    conn = schema.abrir(tmp_path / "vazio.db")
    with pytest.raises(consulta.BancoVazio):
        consulta.contar_por_municipio(conn, "metalurgia", "SP", top=10)
