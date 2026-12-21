# -*- coding: utf-8 -*-
from click.testing import CliRunner

from src.houses.geo_cruzamento import cli
from tests.geo_fixtures import banco_com_fixture


def test_comando_geo_imprime_fonte_e_municipio(tmp_path):
    conn = banco_com_fixture(tmp_path)
    caminho = conn.execute("PRAGMA database_list").fetchone()[2]
    conn.close()
    r = CliRunner().invoke(
        cli.geo, ["metalurgia", "--uf", "SP", "--top", "5"],
        env={"THOTH_GEO_DB": caminho},
    )
    assert r.exit_code == 0, r.output
    assert "São Paulo" in r.output
    assert "Fonte: IBGE/CEMPRE (2024)" in r.output
    assert "Apenas capitais" in r.output


def test_termo_invalido_sai_com_erro(tmp_path):
    conn = banco_com_fixture(tmp_path)
    caminho = conn.execute("PRAGMA database_list").fetchone()[2]
    conn.close()
    r = CliRunner().invoke(cli.geo, ["siderurgia"], env={"THOTH_GEO_DB": caminho})
    assert r.exit_code == 1
