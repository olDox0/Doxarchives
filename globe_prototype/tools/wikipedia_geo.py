# -*- coding: utf-8 -*-
# globe_prototype/tools/wikipedia_geo.py
"""
Extrai coordenadas da tabela geo_tags de um dump da Wikipedia (*-geo_tags.sql.gz).

Cada linha de INSERT traz tuplas (gt_id, gt_page_id, gt_globe, gt_primary, gt_lat, gt_lon,
gt_dim, gt_type, gt_name, gt_country, gt_region). Só a Terra ('earth') é mantida por padrão.
Saída: NDJSON com page_id, name, lat, lng, primary, type, country.

Licença do conteúdo: CC BY-SA 4.0 (Wikipédia). Exige atribuição e mesma licença nos derivados.

Uso:
  python tools/wikipedia_geo.py data/ptwiki-latest-geo_tags.sql.gz saida.ndjson [--limite N] [--todos-globos]
  python tools/wikipedia_geo.py data/ptwiki-latest-geo_tags.sql.gz data/ptwiki_amostra.json --amostra 5000 --pontos
  python tools/wikipedia_geo.py --teste
"""
import argparse
import gzip
import json
import logging
import random
import re
import sys
import tempfile
from pathlib import Path

RE_LINK = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")

COLUNAS = ["gt_id", "gt_page_id", "gt_globe", "gt_primary", "gt_lat", "gt_lon",
           "gt_dim", "gt_type", "gt_name", "gt_country", "gt_region"]
# schema atual do GeoData traz duas colunas extras no fim (gt_lat_int, gt_lon_int); são ignoradas.
COLUNAS_EXTRAS = ["gt_lat_int", "gt_lon_int"]
TAMANHOS_VALIDOS = (len(COLUNAS), len(COLUNAS) + len(COLUNAS_EXTRAS))
LOG_PATH = Path(__file__).resolve().parent / "wikipedia_geo.log"
RE_VALUES = re.compile(r"INSERT INTO `?geo_tags`? VALUES\s*", re.IGNORECASE)


def tuplas(linha: str):
    """Itera sobre as tuplas (listas de valores Python) de uma linha INSERT.
    Trata strings entre aspas simples com escape por barra invertida e por aspas dobradas."""
    s = linha
    i, n = 0, len(s)
    while i < n:
        if s[i] != "(":
            i += 1
            continue
        i += 1
        valores, atual, em_string, tem_valor = [], [], False, False
        while i < n:
            c = s[i]
            if em_string:
                if c == "\\" and i + 1 < n:
                    atual.append(s[i + 1]); i += 2; continue
                if c == "'":
                    if i + 1 < n and s[i + 1] == "'":
                        atual.append("'"); i += 2; continue
                    em_string = False; i += 1; continue
                atual.append(c); i += 1; continue
            if c == "'":
                em_string = True; tem_valor = True; i += 1; continue
            if c in ",)":
                bruto = "".join(atual).strip()
                if tem_valor:
                    valores.append(bruto)
                elif bruto.upper() == "NULL" or bruto == "":
                    valores.append(None)
                else:
                    valores.append(float(bruto) if "." in bruto or "e" in bruto.lower() else int(bruto))
                atual, tem_valor = [], False
                i += 1
                if c == ")":
                    break
                continue
            atual.append(c); i += 1
        yield valores


def limpar_nome(nome: str | None) -> str | None:
    """Remove markup de link wiki ([[a|b]] vira b, [[a]] vira a); vazio vira None."""
    if nome is None:
        return None
    texto = RE_LINK.sub(r"\1", nome).strip()
    return texto or None


def registro(valores: list) -> dict | None:
    """Converte uma tupla em registro; devolve None se o número de colunas não bater."""
    if len(valores) not in TAMANHOS_VALIDOS:
        return None
    d = dict(zip(COLUNAS, valores))  # colunas extras (índices 11 e 12) não são usadas
    return {
        "page_id": d["gt_page_id"],
        "name": limpar_nome(d["gt_name"]),
        "lat": d["gt_lat"],
        "lng": d["gt_lon"],
        "primary": d["gt_primary"],
        "type": d["gt_type"],
        "country": d["gt_country"],
        "globe": d["gt_globe"],
    }


def coordenada_valida(r: dict) -> bool:
    return (r["lat"] is not None and r["lng"] is not None
            and -90 <= r["lat"] <= 90 and -180 <= r["lng"] <= 180)


def abrir(caminho: Path):
    if caminho.suffix == ".gz":
        return gzip.open(caminho, "rt", encoding="utf-8", errors="replace")
    return open(caminho, "rt", encoding="utf-8", errors="replace")


def processar(dump: Path, saida: Path, limite: int | None, todos_globos: bool,
              amostra: int | None = None, seed: int = 42, formato: str = "ndjson") -> dict:
    """Extrai registros. limite: para após N tuplas lidas. amostra: sorteia N registros válidos
    (reservatório, reprodutível com seed) em vez de gravar todos.
    formato: "ndjson" (um registro por linha) ou "pontos" (JSON array para o globo/mapa, só com amostra)."""
    stats = {"linhas_insert": 0, "tuplas": 0, "gravadas": 0, "outro_globo": 0,
             "fora_do_intervalo": 0, "colunas_erradas": 0}
    rng = random.Random(seed)
    reservatorio: list = []
    validas = 0
    parar = False
    with abrir(dump) as f, saida.open("w", encoding="utf-8") as out:
        dentro = False  # o cabeçalho INSERT pode estar sozinho numa linha, com as tuplas nas seguintes
        for linha in f:
            m = RE_VALUES.search(linha)
            if m:
                stats["linhas_insert"] += 1
                dentro = True
                trecho = linha[m.end():]
            elif dentro:
                trecho = linha
            else:
                continue
            if trecho.rstrip().endswith(";"):
                dentro = False
            for valores in tuplas(trecho):
                if limite is not None and stats["tuplas"] >= limite:
                    parar = True
                    break
                stats["tuplas"] += 1
                r = registro(valores)
                if r is None:
                    stats["colunas_erradas"] += 1
                    continue
                if r["globe"] != "earth" and not todos_globos:
                    stats["outro_globo"] += 1
                    continue
                if not coordenada_valida(r):
                    stats["fora_do_intervalo"] += 1
                    continue
                if amostra is None:
                    out.write(json.dumps(r, ensure_ascii=False) + "\n")
                    stats["gravadas"] += 1
                else:
                    validas += 1
                    if len(reservatorio) < amostra:
                        reservatorio.append(r)
                    else:
                        j = rng.randrange(validas)
                        if j < amostra:
                            reservatorio[j] = r
            if parar:
                break
        if amostra is not None and formato == "pontos":
            pontos = [{"lat": r["lat"], "lng": r["lng"],
                       "label": r["name"] or f"wiki:{r['page_id']}", "kind": "wiki"}
                      for r in reservatorio]
            out.write(json.dumps(pontos, ensure_ascii=False))
        elif amostra is not None:
            for r in reservatorio:
                out.write(json.dumps(r, ensure_ascii=False) + "\n")
        if amostra is not None:
            stats["validas_vistas"] = validas
            stats["gravadas"] = len(reservatorio)
    return stats


def teste() -> int:
    print("[TESTE] Extrator geo_tags da Wikipedia")
    erros = 0
    linhas = [
        "-- MySQL dump",
        "LOCK TABLES `geo_tags` WRITE;",
        "INSERT INTO `geo_tags` VALUES (1,100,'earth',1,-23.55,-46.63,10000,'city','São Paulo',NULL,NULL),"
        "(2,101,'earth',0,48.85,2.35,NULL,'city','Paris, França (\\'centro\\')','FR',NULL),"
        "(3,102,'mars',1,10.0,20.0,NULL,'landmark','Cratera Teste',NULL,NULL),"
        "(4,103,'earth',1,95.0,10.0,NULL,'city','Latitude inválida',NULL,NULL),"
        "(5,104,'earth',1,-10.5,-60.2,NULL,'city','D''Oeste',NULL,NULL);",
        "UNLOCK TABLES;",
        "INSERT INTO `geo_tags` VALUES",
        "(7,106,'earth',1,40.7,-74.0,NULL,'city','Nova York',NULL,NULL),",
        "(8,107,'earth',1,-33.9,151.2,NULL,'city','Sydney',NULL,NULL),",
        "(9,108,'earth',0,-9.29305556,-61.80638889,20000,'landmark','',NULL,NULL,NULL,NULL);",
    ]
    tupla_quebrada = "INSERT INTO `geo_tags` VALUES (6,105,'earth',1,1.0);"
    with tempfile.TemporaryDirectory() as tmp:
        dump = Path(tmp) / "mini-geo_tags.sql.gz"
        with gzip.open(dump, "wt", encoding="utf-8") as f:
            f.write("\n".join(linhas + [tupla_quebrada]) + "\n")
        saida = Path(tmp) / "saida.ndjson"
        stats = processar(dump, saida, None, todos_globos=False)
        esperado = {"linhas_insert": 3, "tuplas": 9, "gravadas": 6, "outro_globo": 1,
                    "fora_do_intervalo": 1, "colunas_erradas": 1}
        print(("[OK]" if stats == esperado else "[ER]") + f" contagens: {stats}")
        erros += stats != esperado

        regs = [json.loads(l) for l in saida.read_text(encoding="utf-8").splitlines()]
        nomes = [r["name"] for r in regs]
        ok_escape = "Paris, França ('centro')" in nomes
        ok_aspas = "D'Oeste" in nomes
        ok_multi = {"Nova York", "Sydney", None} <= set(nomes)
        print(("[OK] " if ok_multi else "[ER] ") + "INSERT com tuplas em linhas seguintes")
        erros += not ok_multi
        ok_null = next(r for r in regs if r["name"] == "São Paulo")["country"] is None
        for nome, ok in [("aspas escapadas com barra", ok_escape),
                         ("aspas dobradas", ok_aspas),
                         ("NULL vira None", ok_null)]:
            print(("[OK] " if ok else "[ER] ") + nome)
            erros += not ok

    with tempfile.TemporaryDirectory() as d:
        dump = Path(d) / "t.sql"
        dump.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        st = processar(dump, Path(d) / "l.ndjson", 2, False)
        ok_lim = st["tuplas"] == 2
        print(("[OK] " if ok_lim else "[ER] ") + f"limite exato: {st['tuplas']} tuplas")
        erros += not ok_lim
        st2 = processar(dump, Path(d) / "a.ndjson", None, True, amostra=3, seed=1)
        ok_am = (st2["gravadas"] == 3 and
                 len((Path(d) / "a.ndjson").read_text(encoding="utf-8").splitlines()) == 3)
        print(("[OK] " if ok_am else "[ER] ") + "amostra de 3 registros")
        erros += not ok_am
    ok_nome = (limpar_nome("[[Casa Dr. Juiz]] ou [[Casa Amarela (Oliveira do Conde)|Casa Amarela]]")
               == "Casa Dr. Juiz ou Casa Amarela" and limpar_nome("") is None
               and limpar_nome("  ") is None and limpar_nome(None) is None)
    print(("[OK] " if ok_nome else "[ER] ") + "limpeza de nomes wiki e vazios")
    erros += not ok_nome

    with tempfile.TemporaryDirectory() as d:
        dump = Path(d) / "t.sql"
        dump.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        st_p = processar(dump, Path(d) / "p.json", None, True, amostra=2, seed=1, formato="pontos")
        pts = json.loads((Path(d) / "p.json").read_text(encoding="utf-8"))
        ok_pts = (st_p["gravadas"] == 2 and len(pts) == 2 and set(pts[0]) == {"lat", "lng", "label", "kind"}
                  and all(-90 <= q["lat"] <= 90 and -180 <= q["lng"] <= 180 for q in pts))
        print(("[OK] " if ok_pts else "[ER] ") + "formato de pontos para globo/mapa")
        erros += not ok_pts

    print("[OK] teste concluído sem erros." if erros == 0 else f"[ER] {erros} falha(s).")
    return erros


def main() -> int:
    if "--teste" in sys.argv:
        return teste()
    p = argparse.ArgumentParser(description="Extrai geo_tags de um dump da Wikipedia.")
    p.add_argument("dump", type=Path)
    p.add_argument("saida", type=Path)
    p.add_argument("--limite", type=int, default=None)
    p.add_argument("--todos-globos", action="store_true")
    p.add_argument("--amostra", type=int, default=None, help="sorteia N registros válidos")
    p.add_argument("--seed", type=int, default=42, help="semente da amostra (reprodutível)")
    p.add_argument("--pontos", action="store_true", help="grava JSON para globo/mapa (exige --amostra)")
    args = p.parse_args()
    logging.basicConfig(filename=LOG_PATH, level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.info("início: dump=%s limite=%s todos_globos=%s", args.dump, args.limite, args.todos_globos)
    if args.pontos and args.amostra is None:
        p.error("--pontos exige --amostra")
    stats = processar(args.dump, args.saida, args.limite, args.todos_globos, args.amostra, args.seed,
                      "pontos" if args.pontos else "ndjson")
    logging.info("fim: %s", stats)
    print(json.dumps(stats, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
