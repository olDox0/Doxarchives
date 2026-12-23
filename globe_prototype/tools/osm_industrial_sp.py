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
import gc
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


class Escritor:
    """Escritor em lotes com arquivo temporário (.part) e checkpoint (pitstop).

    Os registros vão para saida.part em lotes de `lote` linhas. Só ao final o .part
    vira saida (renomeação atômica). O checkpoint (<saida>.ckpt.json) indica o status:
    'em_andamento', 'concluido' ou 'interrompido'. Se a execução cair, saida nunca é
    sobrescrita com resultado parcial, e a próxima execução recomeça do zero.
    """

    def __init__(self, saida: Path, lote: int = 5000):
        self.saida = saida
        self.parcial = saida.with_suffix(saida.suffix + ".part")
        self.ckpt = saida.with_suffix(saida.suffix + ".ckpt.json")
        self.lote = lote
        self.buffer: list[str] = []
        self.escritos = 0
        self._arq = None

    def __enter__(self):
        self.saida.parent.mkdir(parents=True, exist_ok=True)
        self._arq = self.parcial.open("w", encoding="utf-8")
        self._status("em_andamento")
        return self

    def add(self, registro: dict) -> None:
        self.buffer.append(json.dumps(registro, ensure_ascii=False) + "\n")
        if len(self.buffer) >= self.lote:
            self._flush()

    def _flush(self) -> None:
        if self.buffer:
            self._arq.writelines(self.buffer)
            self.escritos += len(self.buffer)
            self.buffer.clear()

    def _status(self, status: str, **extra) -> None:
        self.ckpt.write_text(json.dumps({"status": status, "escritos": self.escritos, **extra},
                                        ensure_ascii=False, indent=2), encoding="utf-8")

    def __exit__(self, tipo, valor, tb):
        if tipo is None:
            self._flush()
            self._arq.close()
            self.parcial.replace(self.saida)
            self._status("concluido")
        else:
            if self._arq:
                self._arq.close()
            self.parcial.unlink(missing_ok=True)
            self._status("interrompido", erro=str(valor))
        return False


def _registro_no(o, chaves, bbox) -> dict | None:
    if not o.location.valid():
        return None
    lat, lng = o.location.lat, o.location.lon
    if not dentro_bbox(lat, lng, bbox):
        return None
    return {"osm_id": o.id, "tipo": "node", "nome": o.tags.get("name", ""), "chaves": chaves,
            "lat": round(lat, 7), "lng": round(lng, 7), "precision": "no"}


def _registro_way(w, chaves, bbox) -> tuple[dict | None, str]:
    """Retorna (registro, motivo). Motivo: 'ok', 'sem_coord' ou 'bbox' (fora da caixa)."""
    coords = [(n.lat, n.lon) for n in w.nodes if n.location.valid()]
    if not coords:
        return None, "sem_coord"
    lat = sum(c[0] for c in coords) / len(coords)
    lng = sum(c[1] for c in coords) / len(coords)
    if not dentro_bbox(lat, lng, bbox):
        return None, "bbox"
    reg = {"osm_id": w.id, "tipo": "way", "nome": w.tags.get("name", ""), "chaves": chaves,
           "lat": round(lat, 7), "lng": round(lng, 7), "precision": "centroide"}
    return reg, "ok"


def extrair(pbf: Path, saida: Path, bbox=BBOX_SP_APROX, lote: int = 5000) -> dict:
    """Extrai elementos de interesse do pbf para saida (NDJSON). Retorna contagens.

    Leitura em fluxo: o filtro de chave em C++ descarta, antes do Python, os elementos sem
    nenhuma das chaves de interesse. As coordenadas dos nós são guardadas em um cache em
    disco (sparse_file_array), não na RAM, para que o centroide das áreas funcione sem
    estourar a memória com o extrato inteiro.
    """
    cache = saida.with_suffix(saida.suffix + ".nodes.cache")
    contagem = {"no": 0, "centroide": 0, "ignorados_bbox": 0, "sem_coord": 0,
                "refs_total": 0, "refs_sem_coord": 0}
    amostra_sem_coord: list[int] = []
    chaves_filtro = list(CHAVES_INTERESSE)
    fp = None
    _remover_cache(cache)  # sobra de execução anterior, se o Windows tiver liberado
    try:
        fp = (osmium.FileProcessor(str(pbf))
              .with_locations(f"sparse_file_array,{cache}")
              .with_filter(osmium.filter.KeyFilter(*chaves_filtro)))
        with Escritor(saida, lote=lote) as esc:
            for o in fp:
                if o.is_node():
                    chaves = chaves_relevantes(o.tags)
                    if not chaves:
                        continue
                    reg = _registro_no(o, chaves, bbox)
                    if reg is None:
                        contagem["ignorados_bbox"] += 1
                        continue
                    esc.add(reg)
                    contagem["no"] += 1
                elif o.is_way():
                    chaves = chaves_relevantes(o.tags)
                    if not chaves:
                        continue
                    faltantes = 0
                    for ref in o.nodes:
                        if not ref.location.valid():
                            faltantes += 1
                    contagem["refs_total"] += len(o.nodes)
                    contagem["refs_sem_coord"] += faltantes
                    if faltantes and len(amostra_sem_coord) < 5:
                        amostra_sem_coord.append(o.id)
                    reg, motivo = _registro_way(o, chaves, bbox)
                    if motivo == "sem_coord":
                        contagem["sem_coord"] += 1
                        continue
                    if motivo == "bbox":
                        contagem["ignorados_bbox"] += 1
                        continue
                    esc.add(reg)
                    contagem["centroide"] += 1
            contagem["escritos"] = esc.escritos + len(esc.buffer)
    finally:
        # Solta o leitor antes de apagar o cache: no Windows, arquivo aberto não pode ser removido.
        fp = None
        gc.collect()
        _remover_cache(cache)
    logging.info("Extração concluída: %s", contagem)
    if amostra_sem_coord:
        logging.info("Exemplos de ways com referências sem coordenada (ids): %s", amostra_sem_coord)
    return contagem


def _remover_cache(cache: Path) -> None:
    """Remove o cache de nós. Falha de remoção vira aviso, não erro: o resultado já foi gravado."""
    try:
        cache.unlink(missing_ok=True)
    except OSError as e:
        logging.warning("não foi possível remover o cache %s (%s). Pode ser apagado manualmente.", cache, e)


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
  <node id="8" lat="-23.6300" lon="-46.7300"/>
  <node id="9" lat="-23.6400" lon="-46.7400"/>
  <node id="10" lat="-23.6500" lon="-46.7500"/>
  <node id="11" lat="-22.9100" lon="-43.1800"/>
  <node id="12" lat="-22.9200" lon="-43.1900"/>
  <way id="103">
    <nd ref="11"/><nd ref="12"/><nd ref="4"/>
    <tag k="landuse" v="industrial"/>
  </way>
  <way id="102">
    <nd ref="8"/><nd ref="9"/><nd ref="10"/>
    <tag k="landuse" v="industrial"/>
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
        afirma(contagem["sem_coord"] == 0,
               "área fora da caixa (Rio, way 103) não conta como 'sem coordenada'")
        afirma(all(r["osm_id"] != 103 for r in registros), "área fora da caixa não é gravada")

        # área industrial cujos nós não têm tag: o centroide depende do cache de localização
        w102 = next((r for r in registros if r["osm_id"] == 102), None)
        afirma(w102 is not None, "way industrial com nós sem tag é extraída")
        afirma(w102 is not None and abs(w102["lat"] - (-23.64)) < 1e-4 and abs(w102["lng"] - (-46.74)) < 1e-4,
               "centroide usa coordenadas de nós sem tag (cache de localização)")

        ckpt = json.loads(saida.with_suffix(saida.suffix + ".ckpt.json").read_text(encoding="utf-8"))
        afirma(ckpt["status"] == "concluido" and ckpt["escritos"] == len(registros),
               "checkpoint marca 'concluido' com o total gravado")
        afirma(not saida.with_suffix(saida.suffix + ".part").exists()
               and not saida.with_suffix(saida.suffix + ".nodes.cache").exists(),
               "temporários (.part e cache de nós) são removidos ao final")

        # execução interrompida: não deixa saída parcial no lugar do resultado
        falhou = False
        try:
            extrair(tmp / "inexistente.osm.pbf", tmp / "x.ndjson")
        except Exception:
            falhou = True
        afirma(falhou and not (tmp / "x.ndjson").exists(),
               "entrada inválida falha sem criar a saída final")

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
