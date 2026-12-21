# -*- coding: utf-8 -*-
"""Esquema SQLite do cruzamento geográfico. Dados agregados apenas, sem registros individuais."""
import sqlite3
from pathlib import Path

DDL = """
CREATE TABLE IF NOT EXISTS fontes (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    url TEXT NOT NULL,
    baixado_em TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    licenca TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS municipios (
    codigo_ibge TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    uf_ibge TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cnae (
    codigo TEXT PRIMARY KEY,
    descricao TEXT NOT NULL,
    divisao TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cempre_unidades (
    nivel TEXT NOT NULL,
    codigo_ibge TEXT NOT NULL,
    nome TEXT NOT NULL,
    divisao TEXT NOT NULL,
    unidades INTEGER NOT NULL,
    pessoal INTEGER,
    fonte_id INTEGER NOT NULL REFERENCES fontes(id)
);
CREATE INDEX IF NOT EXISTS ix_cempre_nivel_divisao ON cempre_unidades(nivel, divisao);
"""


def abrir(caminho) -> sqlite3.Connection:
    """Abre (criando se preciso) o banco de cruzamento e garante o esquema."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(caminho)
    conn.executescript(DDL)
    return conn
