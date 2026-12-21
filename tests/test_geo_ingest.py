# -*- coding: utf-8 -*-
from src.houses.geo_cruzamento import ingest, schema
from tests.geo_fixtures import criar_xlsx


def test_ingestao_idempotente(tmp_path):
    conn = schema.abrir(tmp_path / "c.db")
    arquivo = criar_xlsx(tmp_path / "cempre.xlsx")
    r1 = ingest.ingerir_cempre(conn, arquivo, 2024)
    r2 = ingest.ingerir_cempre(conn, arquivo, 2024)
    assert r1.ja_existia is False
    assert r2.ja_existia is True
    assert conn.execute("SELECT COUNT(*) FROM cempre_unidades").fetchone()[0] == r1.linhas == 3


def test_fonte_registra_licenca_e_hash(tmp_path):
    conn = schema.abrir(tmp_path / "c.db")
    ingest.ingerir_cempre(conn, criar_xlsx(tmp_path / "cempre.xlsx"), 2024)
    nome, sha, licenca = conn.execute("SELECT nome, sha256, licenca FROM fontes").fetchone()
    assert nome == "IBGE/CEMPRE (2024)"
    assert len(sha) == 64
    assert "uso interno com atribuição" in licenca
