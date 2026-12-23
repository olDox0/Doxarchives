# -*- coding: utf-8 -*-
# globe_prototype/tools/filtrar_uf.py
"""
Filtra um NDJSON de pontos (ex.: osm_industrial_sp.ndjson) pelo polígono de uma UF,
usando a malha de UFs do IBGE (data/br_ufs.geojson, não versionada).

Entrada: NDJSON com campos lat e lng (como a saída de osm_industrial_sp.py).
Saída: NDJSON só com os pontos dentro do polígono (borda incluída).

Uso:
  python tools/filtrar_uf.py ENTRADA.ndjson SAIDA.ndjson [--uf 35] [--malha data/br_ufs.geojson]
  python tools/filtrar_uf.py --listar-propriedades [--malha data/br_ufs.geojson]
  python tools/filtrar_uf.py --teste

--uf          código IBGE da UF (padrão 35, São Paulo)
--listar-propriedades  mostra as propriedades da malha, para ajustar a chave de busca se preciso

Observação: o ponto é a coordenada gravada (centroide, no caso de áreas). Áreas com centroide
perto da divisa podem ficar do lado errado. Isso é uma limitação conhecida do método.
"""
import argparse
import json
import logging
import sys
import tempfile
from pathlib import Path

from shapely import prepared
from shapely.geometry import Point, shape

BASE = Path(__file__).resolve().parent.parent
MALHA_PADRAO = BASE / "data" / "br_ufs.geojson"

# Chaves comuns em malhas do IBGE, em ordem de preferência.
CHAVES_CODIGO = ["CD_UF", "cd_uf", "CD_GEOCUF", "codarea", "codigo_uf", "UF_CODIGO", "geocodigo", "code"]
CHAVES_NOME = ["NM_UF", "nm_uf", "NM_ESTADO", "nome", "name", "UF_NOME"]


def carregar_malha(caminho: Path) -> dict:
    return json.loads(caminho.read_text(encoding="utf-8"))


def localizar_uf(malha: dict, codigo: str, nome_alternativo: str | None = None) -> dict:
    """Retorna a feature da UF. Procura pelo código IBGE (2 dígitos) e, se não houver, pelo nome."""
    features = malha.get("features", [])
    if not features:
        raise SystemExit("[ER] malha sem features")
    for chave in CHAVES_CODIGO:
        for f in features:
            props = f.get("properties") or {}
            if chave in props and str(props[chave]).zfill(2)[:2] == codigo.zfill(2):
                return f
    if nome_alternativo:
        for chave in CHAVES_NOME:
            for f in features:
                props = f.get("properties") or {}
                if str(props.get(chave, "")).strip().lower() == nome_alternativo.lower():
                    return f
    disponiveis = sorted(features[0].get("properties", {}).keys())
    raise SystemExit(
        f"[ER] UF {codigo} não encontrada. Propriedades da malha: {disponiveis}. "
        "Rode com --listar-propriedades e ajuste CHAVES_CODIGO se necessário."
    )


def filtrar(entrada: Path, saida: Path, geometria, lote: int = 10000) -> dict:
    """Escreve em saida.part só os pontos dentro de geometria, e renomeia ao final."""
    preparada = prepared.prep(geometria)
    contagem = {"lidos": 0, "dentro": 0, "fora": 0, "invalidos": 0}
    saida.parent.mkdir(parents=True, exist_ok=True)
    parcial = saida.with_suffix(saida.suffix + ".part")
    try:
        with entrada.open("r", encoding="utf-8") as fin, parcial.open("w", encoding="utf-8") as fout:
            buffer = []
            for linha in fin:
                if not linha.strip():
                    continue
                contagem["lidos"] += 1
                try:
                    reg = json.loads(linha)
                    ponto = Point(float(reg["lng"]), float(reg["lat"]))
                except (KeyError, TypeError, ValueError):
                    contagem["invalidos"] += 1
                    continue
                if preparada.covers(ponto):
                    buffer.append(linha if linha.endswith("\n") else linha + "\n")
                    contagem["dentro"] += 1
                else:
                    contagem["fora"] += 1
                if len(buffer) >= lote:
                    fout.writelines(buffer)
                    buffer.clear()
            fout.writelines(buffer)
        parcial.replace(saida)
    except BaseException:
        parcial.unlink(missing_ok=True)
        raise
    logging.info("Filtro concluído: %s", contagem)
    return contagem


def geometria_da_uf(malha_caminho: Path, codigo: str, nome: str | None = None):
    malha = carregar_malha(malha_caminho)
    feature = localizar_uf(malha, codigo, nome)
    return shape(feature["geometry"])


# ---------------- testes ----------------
def teste() -> int:
    erros = 0

    def afirma(cond, msg):
        nonlocal erros
        print(f"[{'OK' if cond else 'FALHA'}] {msg}")
        if not cond:
            erros += 1

    tmp = Path(tempfile.mkdtemp())
    malha = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"CD_UF": "35", "NM_UF": "São Paulo"},
         "geometry": {"type": "Polygon", "coordinates": [[[-50, -25], [-44, -25], [-44, -20], [-50, -20], [-50, -25]]]}},
        {"type": "Feature", "properties": {"CD_UF": "33", "NM_UF": "Rio de Janeiro"},
         "geometry": {"type": "Polygon", "coordinates": [[[-44, -25], [-40, -25], [-40, -20], [-44, -20], [-44, -25]]]}},
    ]}
    malha_p = tmp / "malha.geojson"
    malha_p.write_text(json.dumps(malha), encoding="utf-8")

    geo_sp = geometria_da_uf(malha_p, "35")
    afirma(geo_sp.contains(Point(-47, -23)), "ponto no interior de SP está dentro")
    afirma(not geo_sp.covers(Point(-42, -23)), "ponto no RJ está fora de SP")

    geo_nome = geometria_da_uf(malha_p, "99", nome="São Paulo")
    afirma(geo_nome.equals(geo_sp), "busca por nome funciona quando o código não existe")

    try:
        geometria_da_uf(malha_p, "99")
        afirma(False, "UF inexistente deve falhar com mensagem")
    except SystemExit as e:
        afirma("não encontrada" in str(e), "UF inexistente falha com mensagem clara")

    entrada = tmp / "entrada.ndjson"
    linhas = [
        {"osm_id": 1, "lat": -23.5, "lng": -46.6},   # dentro de SP
        {"osm_id": 2, "lat": -22.9, "lng": -43.2},   # RJ
        {"osm_id": 3, "lat": -25.0, "lng": -47.0},   # borda sul (incluída por covers)
        {"osm_id": 4, "lat": -30.0, "lng": -50.0},   # fora
    ]
    entrada.write_text("".join(json.dumps(l) + "\n" for l in linhas) + "linha quebrada\n", encoding="utf-8")
    saida = tmp / "saida.ndjson"
    c = filtrar(entrada, saida, geo_sp)
    ids = [json.loads(l)["osm_id"] for l in saida.read_text(encoding="utf-8").splitlines()]
    afirma(ids == [1, 3], "saída tem só os pontos de SP, borda incluída")
    afirma(c["invalidos"] == 1 and c["lidos"] == 5, "linha inválida é contada e ignorada")
    afirma(not saida.with_suffix(saida.suffix + ".part").exists(), "arquivo temporário é removido")

    print(f"\n{'OK' if erros == 0 else 'FALHAS: ' + str(erros)}")
    return erros


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Filtra pontos pelo polígono de uma UF (malha IBGE).")
    ap.add_argument("entrada", nargs="?", type=Path)
    ap.add_argument("saida", nargs="?", type=Path)
    ap.add_argument("--uf", default="35", help="código IBGE da UF (padrão: 35, São Paulo)")
    ap.add_argument("--nome", help="nome da UF, usado se o código não for encontrado")
    ap.add_argument("--malha", type=Path, default=MALHA_PADRAO)
    ap.add_argument("--listar-propriedades", action="store_true")
    ap.add_argument("--teste", action="store_true")
    args = ap.parse_args(argv)

    if args.teste:
        return teste()
    if args.listar_propriedades:
        malha = carregar_malha(args.malha)
        for f in malha["features"][:3]:
            print(sorted((f.get("properties") or {}).items()))
        print(f"total de features: {len(malha['features'])}")
        return 0
    if not args.entrada or not args.saida:
        ap.error("informe entrada e saída, ou use --teste / --listar-propriedades")
    geometria = geometria_da_uf(args.malha, args.uf, args.nome)
    filtrar(args.entrada, args.saida, geometria)
    return 0


if __name__ == "__main__":
    sys.exit(main())
