from pathlib import Path
from collections import Counter
import sys
import traceback

from src.houses.thoth_engine.zim_reader import ZimReader

ZIM_DIR = Path("data/zim")


def inspect_zim(path: Path) -> bool:
    print(f"\n{'=' * 72}")
    print(f"ARQUIVO: {path}")
    print("=" * 72)

    reader = None
    stats = Counter()
    errors = []
    max_blob_by_cluster = {}

    try:
        reader = ZimReader(path)

        # Primeiro: identificar os blobs referenciados pelas entradas.
        for entry in reader.iter_entries():
            if entry["redirect"]:
                continue

            cluster = entry["cluster"]
            blob = entry["blob"]

            if not 0 <= cluster < reader.cluster_count:
                errors.append(
                    f"Cluster inválido: cluster={cluster}, blob={blob}"
                )
                continue

            stats["normal_entries"] += 1
            current = max_blob_by_cluster.get(cluster, -1)
            max_blob_by_cluster[cluster] = max(current, blob)

        # Segundo: ler e descomprimir cada cluster uma única vez.
        total_blobs = 0

        for idx in range(reader.cluster_count):
            try:
                start, end = reader._cluster_range(idx)

                if not (0 <= start < end <= path.stat().st_size):
                    errors.append(
                        f"Intervalo inválido no cluster {idx}: "
                        f"{start}..{end}"
                    )
                    stats["invalid_ranges"] += 1
                    continue

                blobs = reader.cluster_blobs(idx)
                blob_count = len(blobs)

                stats["clusters_read"] += 1
                stats["blobs_parsed"] += blob_count
                total_blobs += blob_count

                if blob_count == 0:
                    stats["empty_clusters"] += 1

                max_blob = max_blob_by_cluster.get(idx)

                if max_blob is not None and max_blob >= blob_count:
                    errors.append(
                        f"Referência inexistente: cluster={idx}, "
                        f"maior blob referenciado={max_blob}, "
                        f"blobs encontrados={blob_count}"
                    )
                    stats["invalid_blob_refs"] += 1

            except Exception as exc:
                stats["cluster_errors"] += 1
                errors.append(
                    f"Falha no cluster {idx}: "
                    f"{type(exc).__name__}: {exc}"
                )

        # Verificar se todas as referências foram contempladas.
        stats["clusters_referenced"] = len(max_blob_by_cluster)
        stats["clusters_unreferenced"] = (
            reader.cluster_count - len(max_blob_by_cluster)
        )

        print(f"Clusters no header:       {reader.cluster_count:,}")
        print(f"Clusters referenciados:   {stats['clusters_referenced']:,}")
        print(f"Clusters lidos:           {stats['clusters_read']:,}")
        print(f"Clusters não referenciados: {stats['clusters_unreferenced']:,}")
        print(f"Blobs identificados:      {total_blobs:,}")
        print(f"Referências inválidas:    {stats['invalid_blob_refs']:,}")
        print(f"Clusters vazios:          {stats['empty_clusters']:,}")
        print(f"Erros de leitura:         {stats['cluster_errors']:,}")

        if errors:
            print(f"\nFALHAS: {len(errors)}")

            for error in errors[:30]:
                print(f"  [ERRO] {error}")

            if len(errors) > 30:
                print(f"  ... mais {len(errors) - 30} falhas")

            return False

        print("\n[OK] Referências de blobs válidas segundo o parser atual.")
        return True

    except Exception as exc:
        print(f"\n[ERRO FATAL] {type(exc).__name__}: {exc}")
        traceback.print_exc()
        return False

    finally:
        if reader is not None:
            reader.close()


def main():
    files = sorted(ZIM_DIR.glob("*.zim"))

    if not files:
        print(f"[ERRO] Nenhum ZIM encontrado em {ZIM_DIR}")
        return 2

    results = [(path, inspect_zim(path)) for path in files]

    passed = sum(ok for _, ok in results)
    failed = len(results) - passed

    print("\n" + "=" * 72)
    print(f"RESULTADO: {passed} aprovados; {failed} com falhas.")
    print("=" * 72)

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())