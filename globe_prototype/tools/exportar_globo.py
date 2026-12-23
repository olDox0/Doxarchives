# -*- coding: utf-8 -*-
# globe_prototype/tools/exportar_globo.py
"""
Exporta pontos do banco DuckDB para o formato que o globo lê (lista JSON com lat, lng,
label e kind), como em data/sample_points.json.

kind: "direct" para coordenada direta do nó (precision=no);
      "approx" para centroide de área (precision=centroide), conforme o README do protótipo.

Filtros opcionais:
  --bbox LON_MIN,LAT_MIN,LON_MAX,LAT_MAX   recorte por caixa
  --chave landuse=industrial               só elementos com essa chave OSM (pode repetir)
  --busca TEXTO                            nome contém TEXTO (sem acento e caixa)
  --limite N                               máximo de pontos (padrão 50000)

Uso:
  python tools/exportar_globo.py [--db data/thot_geo.duckdb] [--saida data/globo_pontos.json]
  python tools/exportar_globo.py --teste
"""
import argparse
import json
import logging
import sys
import tempfile
from pathlib import Path

import duckdb

BASE = Path(__file__).resolve().parent.parent
DB_PADRAO = BASE / "data" / "thot_geo.duckdb"
SAIDA_PADRAO = BASE / "data" / "globo_pontos.json"
LIMITE_PADRAO = 50000


def montar_consulta(tabela: str, bbox=None, chaves=None, busca=None, limite=LIMITE_PADRAO):
    """Retorna (sql, parametros). Usa parâmetros para tudo que vem do usuário."""
    if not tabela.isidentifier():
        raise SystemExit(f"[ER] nome de tabela inválido: {tabela}")
    where, params = ["lat IS NOT NULL", "lng IS NOT NULL"], []
    if bbox:
        lon_min, lat_min, lon_max, lat_max = bbox
        where.append("lng BETWEEN ? AND ? AND lat BETWEEN ? AND ?")
        params += [lon_min, lon_max, lat_min, lat_max]
    for c in chaves or []:
        where.append("list_contains(chaves, ?)")
        params.append(c)
    if busca:
        where.append("strip_accents(lower(coalesce(nome, ''))) LIKE ?")
        params.append("%" + busca.lower() + "%")
    sql = (f"SELECT lat, lng, nome, precision, chaves FROM {tabela} "
           f"WHERE {' AND '.join(where)} ORDER BY osm_id LIMIT ?")
    params.append(limite)
    return sql, params


def exportar(db: Path, saida: Path, tabela="pontos_osm", bbox=None, chaves=None,
             busca=None, limite=LIMITE_PADRAO) -> int:
    if not db.exists():
        raise SystemExit(f"[ER] banco não encontrado: {db}. Rode carregar_duckdb.py antes.")
    sql, params = montar_consulta(tabela, bbox, chaves, busca, limite)
    con = duckdb.connect(str(db), read_only=True)
    try:
        linhas = con.execute(sql, params).fetchall()
    finally:
        con.close()
    pontos = [{
        "lat": lat,
        "lng": lng,
        "label": nome or "(sem nome)",
        "kind": "direct" if precision == "no" else "approx",
        "chaves": list(ch),
    } for lat, lng, nome, precision, ch in linhas]
    saida.parent.mkdir(parents=True, exist_ok=True)
    parcial = saida.with_suffix(saida.suffix + ".part")
    parcial.write_text(json.dumps(pontos, ensure_ascii=False), encoding="utf-8")
    parcial.replace(saida)
    logging.info("Exportados %s pontos para %s", len(pontos), saida)
    return len(pontos)


# ---------------- testes ----------------
def teste() -> int:
    import shutil

    erros = 0

    def afirma(cond, msg):
        nonlocal erros
        print(f"[{'OK' if cond else 'FALHA'}] {msg}")
        if not cond:
            erros += 1

    tmp = Path(tempfile.mkdtemp())
    try:
        db = tmp / "t.duckdb"
        con = duckdb.connect(str(db))
        con.execute("""CREATE TABLE pontos_osm (osm_id BIGINT, tipo VARCHAR, nome VARCHAR,
                       chaves VARCHAR[], lat DOUBLE, lng DOUBLE, precision VARCHAR)""")
        con.execute("""INSERT INTO pontos_osm VALUES
            (1, 'node', 'Fábrica Alfa', ['landuse=industrial'], -23.5, -46.6, 'no'),
            (2, 'way', '', ['office=company'], -23.6, -46.7, 'centroide'),
            (3, 'node', 'Indústria Beta', ['building=industrial'], -22.9, -43.2, 'no')""")
        con.close()

        saida = tmp / "globo.json"
        n = exportar(db, saida)
        dados = json.loads(saida.read_text(encoding="utf-8"))
        afirma(n == 3 and len(dados) == 3, "exporta todos os pontos sem filtro")
        afirma({"lat", "lng", "label", "kind"} <= set(dados[0]), "formato tem lat, lng, label e kind")
        afirma(dados[1]["kind"] == "approx" and dados[0]["kind"] == "direct",
               "kind segue a precisão (direct para nó, approx para centroide)")
        afirma(dados[1]["label"] == "(sem nome)", "elemento sem nome recebe rótulo padrão")

        n_bbox = exportar(db, saida, bbox=(-47.0, -24.0, -46.0, -23.0))
        afirma(n_bbox == 2, "filtro por caixa geográfica")

        n_chave = exportar(db, saida, chaves=["landuse=industrial"])
        afirma(n_chave == 1, "filtro por chave OSM")

        n_busca = exportar(db, saida, busca="fabrica")
        afirma(n_busca == 1, "busca de nome ignora acento e caixa")

        n_lim = exportar(db, saida, limite=2)
        afirma(n_lim == 2, "limite de pontos é respeitado")

        sql, params = montar_consulta("pontos_osm", busca="x' OR '1'='1")
        afirma("OR '1'='1" not in sql and "x' or" in params[0],
               "texto de busca vai como parâmetro, não concatenado no SQL")

        afirma(not (saida.with_suffix(saida.suffix + ".part")).exists(), "arquivo temporário é removido")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{'OK' if erros == 0 else 'FALHAS: ' + str(erros)}")
    return erros


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Exporta pontos do DuckDB para o globo.")
    ap.add_argument("--db", type=Path, default=DB_PADRAO)
    ap.add_argument("--saida", type=Path, default=SAIDA_PADRAO)
    ap.add_argument("--tabela", default="pontos_osm")
    ap.add_argument("--bbox", help="LON_MIN,LAT_MIN,LON_MAX,LAT_MAX")
    ap.add_argument("--chave", action="append", help="chave OSM, ex.: landuse=industrial (pode repetir)")
    ap.add_argument("--busca", help="trecho do nome (sem acento e caixa)")
    ap.add_argument("--limite", type=int, default=LIMITE_PADRAO)
    ap.add_argument("--teste", action="store_true")
    args = ap.parse_args(argv)
    if args.teste:
        return teste()
    bbox = tuple(float(x) for x in args.bbox.split(",")) if args.bbox else None
    exportar(args.db, args.saida, args.tabela, bbox, args.chave, args.busca, args.limite)
    return 0


if __name__ == "__main__":
    sys.exit(main())
