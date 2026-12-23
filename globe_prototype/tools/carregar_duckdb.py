# -*- coding: utf-8 -*-
# globe_prototype/tools/carregar_duckdb.py
"""
Carrega um NDJSON de pontos (saída de osm_industrial_sp.py / filtrar_uf.py) em uma tabela
DuckDB local, para consultas (filtros por nome, chave OSM, caixa geográfica).

A tabela é reconstruída dentro de uma transação e trocada de uma vez: se a carga falhar,
a tabela anterior continua intacta.

Uso:
  python tools/carregar_duckdb.py ENTRADA.ndjson [--db data/thot_geo.duckdb] [--tabela pontos_osm]
  python tools/carregar_duckdb.py --teste
"""
import argparse
import logging
import sys
import tempfile
from pathlib import Path

import duckdb

BASE = Path(__file__).resolve().parent.parent
DB_PADRAO = BASE / "data" / "thot_geo.duckdb"

ESQUEMA = {
    "osm_id": "BIGINT",
    "tipo": "VARCHAR",
    "nome": "VARCHAR",
    "chaves": "VARCHAR[]",
    "lat": "DOUBLE",
    "lng": "DOUBLE",
    "precision": "VARCHAR",
}


def carregar(entrada: Path, db: Path, tabela: str = "pontos_osm") -> int:
    """Carrega entrada em db.tabela. Retorna o número de linhas carregadas."""
    if not entrada.is_file():
        raise SystemExit(f"[ER] arquivo não encontrado: {entrada}")
    if not tabela.isidentifier():
        raise SystemExit(f"[ER] nome de tabela inválido: {tabela}")
    db.parent.mkdir(parents=True, exist_ok=True)
    colunas = ", ".join(f"'{k}': '{v}'" for k, v in ESQUEMA.items())
    con = duckdb.connect(str(db))
    try:
        con.execute("BEGIN TRANSACTION")
        con.execute(f"""
            CREATE OR REPLACE TABLE {tabela}__novo AS
            SELECT *, ? AS origem_arquivo, now() AS carregado_em
            FROM read_json('{entrada.as_posix()}', format='newline_delimited', columns={{{colunas}}})
        """, [entrada.name])
        con.execute(f"DROP TABLE IF EXISTS {tabela}")
        con.execute(f"ALTER TABLE {tabela}__novo RENAME TO {tabela}")
        con.execute("COMMIT")
        n = con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0]
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    logging.info("Carregado: %s linhas na tabela %s (banco %s)", n, tabela, db)
    return n


# ---------------- testes ----------------
def teste() -> int:
    import json
    import shutil

    erros = 0

    def afirma(cond, msg):
        nonlocal erros
        print(f"[{'OK' if cond else 'FALHA'}] {msg}")
        if not cond:
            erros += 1

    tmp = Path(tempfile.mkdtemp())
    try:
        entrada = tmp / "pontos.ndjson"
        linhas = [
            {"osm_id": 1, "tipo": "node", "nome": "Fábrica A", "chaves": ["landuse=industrial"],
             "lat": -23.5, "lng": -46.6, "precision": "no"},
            {"osm_id": 2, "tipo": "way", "nome": "", "chaves": ["office=company"],
             "lat": -23.6, "lng": -46.7, "precision": "centroide"},
        ]
        entrada.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas), encoding="utf-8")
        db = tmp / "teste.duckdb"

        n = carregar(entrada, db)
        afirma(n == 2, "carrega todas as linhas")

        con = duckdb.connect(str(db))
        nomes = con.execute("SELECT nome FROM pontos_osm ORDER BY osm_id").fetchall()
        afirma(nomes == [("Fábrica A",), ("",)], "acentos e campos vazios são preservados")
        chaves = con.execute("SELECT chaves FROM pontos_osm WHERE osm_id = 1").fetchone()[0]
        afirma(list(chaves) == ["landuse=industrial"], "lista de chaves OSM é lida como array")
        origem = con.execute("SELECT DISTINCT origem_arquivo FROM pontos_osm").fetchone()[0]
        afirma(origem == "pontos.ndjson", "registra o arquivo de origem em cada linha")
        con.close()

        # recarga substitui a tabela sem duplicar
        n2 = carregar(entrada, db)
        con = duckdb.connect(str(db))
        afirma(n2 == 2 and con.execute("SELECT count(*) FROM pontos_osm").fetchone()[0] == 2,
               "recarga substitui a tabela (sem duplicar)")
        con.close()

        # falha na carga preserva a tabela anterior
        ruim = tmp / "ruim.ndjson"
        ruim.write_text('{"osm_id": "não é número", "lat": 1, "lng": 1}\n', encoding="utf-8")
        falhou = False
        try:
            carregar(ruim, db)
        except Exception:
            falhou = True
        con = duckdb.connect(str(db))
        afirma(falhou and con.execute("SELECT count(*) FROM pontos_osm").fetchone()[0] == 2,
               "carga com erro mantém a tabela anterior intacta")
        con.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{'OK' if erros == 0 else 'FALHAS: ' + str(erros)}")
    return erros


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Carrega NDJSON de pontos em DuckDB.")
    ap.add_argument("entrada", nargs="?", type=Path)
    ap.add_argument("--db", type=Path, default=DB_PADRAO)
    ap.add_argument("--tabela", default="pontos_osm")
    ap.add_argument("--teste", action="store_true")
    args = ap.parse_args(argv)
    if args.teste:
        return teste()
    if not args.entrada:
        ap.error("informe o NDJSON de entrada, ou use --teste")
    carregar(args.entrada, args.db, args.tabela)
    return 0


if __name__ == "__main__":
    sys.exit(main())
