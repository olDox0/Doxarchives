# -*- coding: utf-8 -*-
# globe_prototype/tools/osm_industrial_sp.py
"""
Extrai do OpenStreetMap (extrato .osm.pbf local) os elementos industriais e de escritório
dentro de uma caixa geográfica, em streaming. Licença de origem: ODbL (© OpenStreetMap).

Entrada: extrato .osm.pbf (ex.: baixado manualmente do Geofabrik, fora do git).
Saída: NDJSON, uma linha por elemento:
  {osm_id, tipo, nome, chaves, lat, lng, precision}

precision:
  "no"        ponto (nó) com coordenada direta
  "centroide" way (área) reduzida à média simples dos nós da borda (aproximação)

Uso:
  python tools/osm_industrial_sp.py CAMINHO/extrato.osm.pbf saida.ndjson [--bbox LON_MIN,LAT_MIN,LON_MAX,LAT_MAX]
  python tools/osm_industrial_sp.py --teste

--bbox  filtra por caixa aproximada. Padrão: caixa aproximada do estado de São Paulo.
        Não é o limite oficial da UF; para recorte exato use a malha do IBGE (br_ufs).

Observação: relações do tipo multipolygon (áreas com buracos) não são tratadas nesta fase.
"""
import argparse
import json
import logging
import sys
import tempfile
from pathlib import Path

import osmium

# Caixa aproximada de SP (lon_min, lat_min, lon_max, lat_max). Não é o limite oficial.
BBOX_SP_APROX = (-53.2, -25.4, -44.1, -19.7)

# Chaves OSM de interesse. Um elemento é mantido se tiver pelo menos uma delas.
CHAVES_INTERESSE = {
    "landuse": {"industrial"},
    "building": {"industrial", "office"},
    "office": None,      # qualquer valor
    "industrial": None,  # qualquer valor
}

LOG_PATH = Path(__file__).resolve().parent / "osm_industrial_sp.log"


def chaves_relevantes(tags) -> list[str]:
    """Retorna as chaves OSM que tornam o elemento de interesse (lista vazia se nenhuma)."""
    achadas = []
    for chave, valores in CHAVES_INTERESSE.items():
        if chave not in tags:
            continue
        valor = tags[chave]
        if valores is None or valor in valores:
            achadas.append(f"{chave}={valor}")
    return achadas


def dentro_bbox(lat: float, lng: float, bbox) -> bool:
    lon_min, lat_min, lon_max, lat_max = bbox
    return lon_min <= lng <= lon_max and lat_min <= lat <= lat_max


class Extrator(osmium.SimpleHandler):
    """Lê o extrato em uma passada e escreve NDJSON."""

    def __init__(self, saida, bbox):
        super().__init__()
        self.saida = saida
        self.bbox = bbox
        self.contagem = {"no": 0, "centroide": 0, "ignorados_bbox": 0, "sem_coord": 0}

    def _escrever(self, registro: dict):
        self.saida.write(json.dumps(registro, ensure_ascii=False) + "\n")

    def node(self, n):
        if not n.location.valid():
            self.contagem["sem_coord"] += 1
            return
        chaves = chaves_relevantes(n.tags)
        if not chaves:
            return
        lat, lng = n.location.lat, n.location.lon
        if not dentro_bbox(lat, lng, self.bbox):
            self.contagem["ignorados_bbox"] += 1
            return
        self._escrever({
            "osm_id": n.id,
            "tipo": "node",
            "nome": n.tags.get("name", ""),
            "chaves": chaves,
            "lat": round(lat, 7),
            "lng": round(lng, 7),
            "precision": "no",
        })
        self.contagem["no"] += 1

    def way(self, w):
        chaves = chaves_relevantes(w.tags)
        if not chaves:
            return
        coords = [(n.lat, n.lon) for n in w.nodes if n.location.valid()]
        if not coords:
            self.contagem["sem_coord"] += 1
            return
        lat = sum(c[0] for c in coords) / len(coords)
        lng = sum(c[1] for c in coords) / len(coords)
        if not dentro_bbox(lat, lng, self.bbox):
            self.contagem["ignorados_bbox"] += 1
            return
        self._escrever({
            "osm_id": w.id,
            "tipo": "way",
            "nome": w.tags.get("name", ""),
            "chaves": chaves,
            "lat": round(lat, 7),
            "lng": round(lng, 7),
            "precision": "centroide",
        })
        self.contagem["centroide"] += 1


def extrair(pbf: Path, saida: Path, bbox=BBOX_SP_APROX) -> dict:
    """Extrai elementos de interesse do pbf para saida (NDJSON). Retorna contagens."""
    with open(saida, "w", encoding="utf-8") as f:
        handler = Extrator(f, bbox)
        # locations=True: necessário para calcular o centroide das ways a partir dos nós.
        handler.apply_file(str(pbf), locations=True)
    logging.info("Extração concluída: %s", handler.contagem)
    return handler.contagem


# ---------------- testes ----------------
OSM_TESTE = """<?xml version='1.0' encoding='UTF-8'?>
<osm version="0.6">
  <node id="1" lat="-23.5505" lon="-46.6333">
    <tag k="office" v="company"/>
    <tag k="name" v="Escritório Teste"/>
  </node>
  <node id="2" lat="-23.5600" lon="-46.6400"/>
  <node id="3" lat="-23.5700" lon="-46.6500">
    <tag k="landuse" v="residential"/>
  </node>
  <node id="4" lat="-22.9000" lon="-43.1700">
    <tag k="industrial" v="factory"/>
    <tag k="name" v="Fora de SP"/>
  </node>
  <node id="5" lat="-23.6000" lon="-46.7000">
    <tag k="building" v="industrial"/>
  </node>
  <node id="6" lat="-23.6100" lon="-46.7100">
    <tag k="building" v="industrial"/>
  </node>
  <node id="7" lat="-23.6200" lon="-46.7200">
    <tag k="building" v="industrial"/>
  </node>
  <way id="100">
    <nd ref="5"/><nd ref="6"/><nd ref="7"/>
    <tag k="landuse" v="industrial"/>
    <tag k="name" v="Área Industrial Teste"/>
  </way>
  <way id="101">
    <nd ref="1"/><nd ref="2"/>
    <tag k="highway" v="residential"/>
  </way>
</osm>
"""


def teste() -> int:
    erros = 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        osm = tmp / "fixture.osm"
        osm.write_text(OSM_TESTE, encoding="utf-8")
        saida = tmp / "saida.ndjson"

        # osmium lê XML também; apply_file aceita .osm
        contagem = extrair(osm, saida)
        registros = [json.loads(l) for l in saida.read_text(encoding="utf-8").splitlines() if l]
        ids = {(r["tipo"], r["osm_id"]) for r in registros}

        def afirma(cond: bool, msg: str):
            nonlocal erros
            if cond:
                print(f"[OK] {msg}")
            else:
                print(f"[FALHA] {msg}")
                erros += 1

        afirma(("node", 1) in ids, "escritório em SP (node 1) é extraído")
        afirma(("node", 3) not in ids, "residencial (node 3) é descartado")
        afirma(("node", 4) not in ids, "fábrica fora da bbox (Rio, node 4) é descartada")
        afirma(("node", 5) in ids and ("node", 6) in ids and ("node", 7) in ids,
               "nós com building=industrial em SP são extraídos")
        afirma(("way", 100) in ids, "way landuse=industrial em SP é extraída como centroide")
        afirma(("way", 101) not in ids, "way highway (101) é descartada")

        w100 = next(r for r in registros if r["osm_id"] == 100)
        afirma(w100["precision"] == "centroide", "way marcada como precision=centroide")
        afirma(abs(w100["lat"] - (-23.61)) < 1e-4 and abs(w100["lng"] - (-46.71)) < 1e-4,
               "centroide da way é a média dos nós da borda")

        n1 = next(r for r in registros if r["osm_id"] == 1)
        afirma(n1["precision"] == "no" and n1["nome"] == "Escritório Teste",
               "nó mantém nome e marca precision=no")

        afirma(contagem["ignorados_bbox"] >= 1, "contagem registra descartes por bbox")

    print(f"\n{'OK' if erros == 0 else 'FALHAS: ' + str(erros)}")
    return erros


def main(argv=None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(LOG_PATH, encoding="utf-8"), logging.StreamHandler(sys.stderr)],
    )
    ap = argparse.ArgumentParser(description="Extrai elementos industriais/escritórios do OSM (.osm.pbf).")
    ap.add_argument("pbf", nargs="?", type=Path)
    ap.add_argument("saida", nargs="?", type=Path)
    ap.add_argument("--bbox", help="LON_MIN,LAT_MIN,LON_MAX,LAT_MAX (padrão: SP aproximado)")
    ap.add_argument("--teste", action="store_true", help="roda os testes com fixture")
    args = ap.parse_args(argv)

    if args.teste:
        return teste()
    if not args.pbf or not args.saida:
        ap.error("informe o pbf e o arquivo de saída, ou use --teste")

    bbox = BBOX_SP_APROX
    if args.bbox:
        bbox = tuple(float(x) for x in args.bbox.split(","))
    extrair(args.pbf, args.saida, bbox)
    return 0


if __name__ == "__main__":
    sys.exit(main())
