# -*- coding: utf-8 -*-
# globe_prototype/tools/wikidata_coords.py
"""
Extrai coordenadas (P625) de um dump JSON do Wikidata, em streaming.

Entrada: dump de entidades (.json.bz2 ou .json.gz). Cada linha é uma entidade, em um array JSON.
Saída: NDJSON, uma linha por coordenada: {id, label, lat, lng, precision, globe, rank}.

Uso:
  python tools/wikidata_coords.py CAMINHO/dump.json.bz2 saida.ndjson [--limite N] [--so-terra]
  python tools/wikidata_coords.py --teste

--limite N   processa só as N primeiras entidades (para testar sem ler o dump inteiro)
--so-terra   mantém só coordenadas cujo globo é a Terra (Q2)
"""
import argparse
import bz2
import gzip
import json
import logging
import sys
import tempfile
from pathlib import Path

GLOBO_TERRA = "http://www.wikidata.org/entity/Q2"
LOG_PATH = Path(__file__).resolve().parent / "wikidata_coords.log"


def abrir(caminho: Path):
    """Abre o dump em modo texto, de forma streaming, pela extensão."""
    if caminho.suffix == ".bz2":
        return bz2.open(caminho, "rt", encoding="utf-8")
    if caminho.suffix == ".gz":
        return gzip.open(caminho, "rt", encoding="utf-8")
    return open(caminho, "rt", encoding="utf-8")


def rotulo(entidade: dict) -> str | None:
    """Rótulo em português, ou em inglês se não houver."""
    labels = entidade.get("labels", {})
    for lang in ("pt", "pt-br", "en"):
        if lang in labels:
            return labels[lang].get("value")
    return None


def extrair_linha(linha: str):
    """Devolve uma lista de registros (um por coordenada P625) ou [] se a linha não tiver coordenadas."""
    linha = linha.strip().rstrip(",")
    if not linha or linha in ("[", "]"):
        return []
    entidade = json.loads(linha)
    claims = entidade.get("claims", {}).get("P625", [])
    registros = []
    for claim in claims:
        if claim.get("rank") == "deprecated":
            continue
        snak = claim.get("mainsnak", {})
        if snak.get("snaktype") != "value":
            continue
        valor = snak["datavalue"]["value"]
        registros.append({
            "id": entidade.get("id"),
            "label": rotulo(entidade),
            "lat": valor["latitude"],
            "lng": valor["longitude"],
            "precision": valor.get("precision"),
            "globe": valor.get("globe", GLOBO_TERRA),
            "rank": claim.get("rank"),
        })
    return registros


def processar(dump: Path, saida: Path, limite: int | None, so_terra: bool) -> dict:
    stats = {"entidades": 0, "com_coordenada": 0, "gravadas": 0, "fora_da_terra": 0, "erros": 0}
    with abrir(dump) as f, saida.open("w", encoding="utf-8") as out:
        for linha in f:
            if linha.strip().rstrip(",") in ("", "[", "]"):
                continue  # linhas de estrutura do array, não são entidades
            if limite is not None and stats["entidades"] >= limite:
                break
            stats["entidades"] += 1
            try:
                registros = extrair_linha(linha)
            except (json.JSONDecodeError, KeyError, TypeError) as e:
                stats["erros"] += 1
                logging.warning("linha %d ignorada: %s", stats["entidades"], e)
                continue
            if registros:
                stats["com_coordenada"] += 1
            for r in registros:
                if r["globe"] != GLOBO_TERRA:
                    stats["fora_da_terra"] += 1
                    if so_terra:
                        continue
                out.write(json.dumps(r, ensure_ascii=False) + "\n")
                stats["gravadas"] += 1
    return stats


def teste() -> int:
    """Auto-teste com um dump sintético, pequeno, em arquivo temporário."""
    print("[TESTE] Extrator de coordenadas do Wikidata")
    entidades = [
        {"type": "item", "id": "Q1", "labels": {"en": {"value": "Teste A"}},
         "claims": {"P625": [{"rank": "normal", "mainsnak": {"snaktype": "value", "datavalue": {
             "value": {"latitude": -23.55, "longitude": -46.63, "precision": 1e-05,
                       "globe": GLOBO_TERRA}, "type": "globecoordinate"}}}]}},
        {"type": "item", "id": "Q2", "labels": {"pt": {"value": "Teste B"}, "en": {"value": "B"}},
         "claims": {"P625": [{"rank": "deprecated", "mainsnak": {"snaktype": "value", "datavalue": {
             "value": {"latitude": 0, "longitude": 0, "globe": GLOBO_TERRA}, "type": "globecoordinate"}}}]}},
        {"type": "item", "id": "Q3", "labels": {"en": {"value": "Marte"}},
         "claims": {"P625": [{"rank": "normal", "mainsnak": {"snaktype": "value", "datavalue": {
             "value": {"latitude": 10.0, "longitude": 20.0, "globe": "http://www.wikidata.org/entity/Q111"},
             "type": "globecoordinate"}}}]}},
        {"type": "item", "id": "Q4", "labels": {"en": {"value": "Sem coordenada"}}, "claims": {}},
        {"type": "item", "id": "Q5", "labels": {"en": {"value": "Valor desconhecido"}},
         "claims": {"P625": [{"rank": "normal", "mainsnak": {"snaktype": "somevalue"}}]}},
    ]
    erros = 0
    with tempfile.TemporaryDirectory() as tmp:
        dump = Path(tmp) / "mini.json.gz"
        with gzip.open(dump, "wt", encoding="utf-8") as f:
            f.write("[\n")
            f.write(",\n".join(json.dumps(e) for e in entidades))
            f.write("\n]\n")
        saida = Path(tmp) / "saida.ndjson"

        stats = processar(dump, saida, None, so_terra=False)
        # Q2 é 'deprecated' e Q4 não tem coordenada; Q5 não tem valor. Q3 é de Marte.
        esperado = {"entidades": 5, "com_coordenada": 2, "gravadas": 2, "fora_da_terra": 1, "erros": 0}
        if stats == esperado:
            print(f"[OK] contagens: {stats}")
        else:
            print(f"[ER] contagens esperadas {esperado}, obtidas {stats}")
            erros += 1

        linhas = [json.loads(l) for l in saida.read_text(encoding="utf-8").splitlines()]
        ids = [r["id"] for r in linhas]
        if ids == ["Q1", "Q3"]:
            print("[OK] ids gravados na ordem do dump, sem o deprecated (Q2)")
        else:
            print(f"[ER] ids gravados {ids}")
            erros += 1

        q1 = next(r for r in linhas if r["id"] == "Q1")
        if q1["lat"] == -23.55 and q1["lng"] == -46.63 and q1["label"] == "Teste A":
            print("[OK] lat/lng e rótulo corretos (São Paulo)")
        else:
            print(f"[ER] Q1 incorreto: {q1}")
            erros += 1

        if not any(r["rank"] == "deprecated" for r in linhas):
            print("[OK] coordenadas deprecated não entram na saída")
        else:
            print("[ER] coordenada deprecated apareceu na saída")
            erros += 1

        stats2 = processar(dump, saida, None, so_terra=True)
        if stats2["gravadas"] == 1 and stats2["fora_da_terra"] == 1:
            print("[OK] --so-terra descarta coordenadas de outros globos")
        else:
            print(f"[ER] --so-terra: {stats2}")
            erros += 1

    print("[OK] teste concluído sem erros." if erros == 0 else f"[ER] {erros} falha(s).")
    return erros


def main() -> int:
    if "--teste" in sys.argv:
        return teste()
    p = argparse.ArgumentParser(description="Extrai P625 de um dump do Wikidata.")
    p.add_argument("dump", type=Path)
    p.add_argument("saida", type=Path)
    p.add_argument("--limite", type=int, default=None)
    p.add_argument("--so-terra", action="store_true")
    args = p.parse_args()
    logging.basicConfig(filename=LOG_PATH, level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.info("início: dump=%s saida=%s limite=%s so_terra=%s", args.dump, args.saida, args.limite, args.so_terra)
    stats = processar(args.dump, args.saida, args.limite, args.so_terra)
    logging.info("fim: %s", stats)
    print(json.dumps(stats, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(teste() if "--teste" in sys.argv else main())
