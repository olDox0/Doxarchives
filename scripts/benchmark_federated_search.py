"""Measure real Hades single-source and sequential federated search.

Example (same Hades repeated to measure source-count overhead):
    python scripts/benchmark_federated_search.py --db data/thoth.db \
        --dict data/thoth_dictionary.zdict --replicas 3

Example (independent Hades databases):
    python scripts/benchmark_federated_search.py \
        --db data/hades_a.db --db data/hades_b.db --db data/hades_c.db \
        --dict data/dict_a.zdict --dict data/dict_b.zdict --dict data/dict_c.zdict

The benchmark opens databases through the production HadesAdapter/NexusSearcher
path. It performs searches only; it does not write to the Hades databases.
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Permit direct execution from the repository root on Windows.
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.houses.thoth_engine.federated import FederatedEngine, HadesSource


DEFAULT_QUERIES = (
    "Python",
    "programação",
    "computador",
    "Brasil",
    "algoritmo",
    "Linux",
    "linguagem",
)


def percentile95(values):
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = max(0, min(len(ordered) - 1, int(0.95 * len(ordered) + 0.999999) - 1))
    return ordered[index]


def summary(values):
    return {
        "samples": len(values),
        "median_ms": round(statistics.median(values), 3),
        "mean_ms": round(statistics.fmean(values), 3),
        "p95_ms": round(percentile95(values), 3),
        "min_ms": round(min(values), 3),
        "max_ms": round(max(values), 3),
    }


def timed_search(engine, query, limit, per_source_limit):
    started = time.perf_counter_ns()
    response = engine.search(
        query,
        limit=limit,
        per_source_limit=per_source_limit,
    )
    elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
    return elapsed_ms, response


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db", action="append", required=True,
        help="Caminho de um banco Hades. Repita para cada fonte.",
    )
    parser.add_argument(
        "--dict", dest="dicts", action="append",
        help="Dicionário Zstd correspondente. Informe uma vez para todos "
             "os bancos ou repita uma vez por banco. Omitido = sem dicionário.",
    )
    parser.add_argument(
        "--replicas", type=int, default=1,
        help="Repete o primeiro banco como fontes independentes de teste "
             "(útil para medir overhead; não simula corpora distintos).",
    )
    parser.add_argument("--query", action="append", dest="queries")
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--repetitions", type=int, default=7)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--per-source-limit", type=int, default=10)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()

    if args.replicas < 1 or args.warmups < 0 or args.repetitions < 1:
        parser.error("replicas/repetitions devem ser positivos; warmups não pode ser negativo")
    if args.limit < 1 or args.per_source_limit < 1:
        parser.error("limit e per-source-limit devem ser maiores que zero")
    if args.dicts and len(args.dicts) not in (1, len(args.db)):
        parser.error("informe --dict uma vez ou exatamente uma vez por --db")
    return args


def build_sources(args):
    dbs = list(args.db)
    dicts = list(args.dicts or [])
    if args.replicas > 1:
        dbs = [dbs[0]] * args.replicas
        if len(dicts) == 1:
            dicts = dicts * args.replicas
        elif dicts:
            dicts = [dicts[0]] * args.replicas

    if len(dicts) == 1:
        dicts *= len(dbs)
    if not dicts:
        dicts = [None] * len(dbs)

    sources = []
    for index, (db_path, dict_path) in enumerate(zip(dbs, dicts), start=1):
        path = Path(db_path)
        if not path.is_file():
            raise FileNotFoundError(f"Banco não encontrado: {path}")
        if dict_path and not Path(dict_path).is_file():
            raise FileNotFoundError(f"Dicionário não encontrado: {dict_path}")
        sources.append(HadesSource(f"hades_{index}", path, dict_path))
    return sources


def run_benchmark(args, sources):
    queries = tuple(args.queries or DEFAULT_QUERIES)
    max_sources = min(3, len(sources))
    records = []

    for query in queries:
        for source_count in range(1, max_sources + 1):
            selected = sources[:source_count]
            single_engines = [
                FederatedEngine([source]) for source in selected
            ]
            federated = FederatedEngine(selected)

            for _ in range(args.warmups):
                for engine in single_engines:
                    timed_search(engine, query, args.limit, args.per_source_limit)
                timed_search(federated, query, args.limit, args.per_source_limit)

            baseline_samples = []
            federated_samples = []
            last_single_counts = []
            last_response = None

            for _ in range(args.repetitions):
                baseline_total = 0.0
                single_counts = []
                for engine in single_engines:
                    elapsed, response = timed_search(
                        engine, query, args.limit, args.per_source_limit
                    )
                    baseline_total += elapsed
                    single_counts.append({
                        "results": len(response.results),
                        "failures": len(response.failures),
                    })

                fed_elapsed, fed_response = timed_search(
                    federated, query, args.limit, args.per_source_limit
                )
                baseline_samples.append(baseline_total)
                federated_samples.append(fed_elapsed)
                last_single_counts = single_counts
                last_response = fed_response

            baseline = summary(baseline_samples)
            fused = summary(federated_samples)
            overhead = fused["median_ms"] - baseline["median_ms"]
            records.append({
                "query": query,
                "source_count": source_count,
                "single_source_total": baseline,
                "federated": fused,
                "median_overhead_ms": round(overhead, 3),
                "median_overhead_percent": (
                    round((overhead / baseline["median_ms"]) * 100, 2)
                    if baseline["median_ms"] > 0 else None
                ),
                "single_source_last_counts": last_single_counts,
                "federated_last": {
                    "results": len(last_response.results),
                    "sources_queried": last_response.sources_queried,
                    "failures": [
                        {"source_id": failure.source_id, "error": failure.error}
                        for failure in last_response.failures
                    ],
                },
            })
    return records


def main():
    args = parse_args()
    sources = build_sources(args)
    records = run_benchmark(args, sources)
    report = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "platform": platform.platform(),
        "database_sources": [
            {
                "source_id": source.source_id,
                "db_path": str(source.db_path),
                "dict_path": str(source.dict_path) if source.dict_path else None,
            }
            for source in sources
        ],
        "replica_mode": args.replicas > 1,
        "warmups": args.warmups,
        "repetitions": args.repetitions,
        "global_limit": args.limit,
        "per_source_limit": args.per_source_limit,
        "records": records,
    }

    print("FEDERATED SEARCH BENCHMARK")
    print(f"Fontes configuradas: {len(sources)} | consultas: {len(args.queries or DEFAULT_QUERIES)}")
    print(f"Aquecimento: {args.warmups} | repetições: {args.repetitions}")
    print("Consulta | Fontes | Base mediana ms | Federada mediana ms | Overhead ms | Resultados")
    for item in records:
        print(
            f"{item['query']} | {item['source_count']} | "
            f"{item['single_source_total']['median_ms']:.3f} | "
            f"{item['federated']['median_ms']:.3f} | "
            f"{item['median_overhead_ms']:.3f} | "
            f"{item['federated_last']['results']}"
        )

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"JSON salvo em: {args.json_out}")


if __name__ == "__main__":
    main()
