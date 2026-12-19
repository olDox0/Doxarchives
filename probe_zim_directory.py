from pathlib import Path
from collections import Counter
import sys

from src.houses.thoth_engine.zim_reader import ZimReader

ZIM_DIR = Path("data/zim")


def inspect_zim(path: Path) -> bool:
    print(f"\n{'=' * 72}")
    print(f"ARQUIVO: {path}")
    print(f"{'=' * 72}")

    reader = None
    errors = []
    stats = Counter()

    try:
        reader = ZimReader(path)

        file_size = path.stat().st_size
        pointers = reader.entry_ptrs()

        print(f"Versão ZIM:       {reader.major}.{reader.minor}")
        print(f"Tamanho:          {file_size:,} bytes")
        print(f"Entradas header:  {reader.entry_count:,}")
        print(f"Clusters header:  {reader.cluster_count:,}")
        print(f"Pointers lidos:   {len(pointers):,}")

        if len(pointers) != reader.entry_count:
            errors.append(
                f"Quantidade de pointers incorreta: {len(pointers)}"
            )

        previous = -1

        for index, entry in enumerate(reader.iter_entries()):
            stats["entries"] += 1

            pointer = pointers[index]

            if pointer <= previous:
                errors.append(
                    f"Pointer fora de ordem: índice={index}, valor={pointer}"
                )

            if pointer < 80 or pointer >= file_size:
                errors.append(
                    f"Pointer fora do arquivo: índice={index}, valor={pointer}"
                )

            previous = pointer

            if not entry["url"]:
                stats["empty_url"] += 1

            if not entry["title"]:
                stats["empty_title"] += 1

            if entry["redirect"]:
                stats["redirects"] += 1
                target = entry["target"]

                if not 0 <= target < reader.entry_count:
                    errors.append(
                        f"Redirect inválido: índice={index}, target={target}"
                    )
            else:
                stats["normal"] += 1

                cluster = entry["cluster"]
                blob = entry["blob"]

                if not 0 <= cluster < reader.cluster_count:
                    errors.append(
                        f"Cluster inválido: entrada={index}, cluster={cluster}"
                    )

                if blob < 0:
                    errors.append(
                        f"Blob negativo: entrada={index}, blob={blob}"
                    )

        if stats["entries"] != reader.entry_count:
            errors.append(
                f"Contagem divergente: iteradas={stats['entries']}, "
                f"header={reader.entry_count}"
            )

        print("\nESTATÍSTICAS")
        print(f"Entradas percorridas: {stats['entries']:,}")
        print(f"Entradas normais:     {stats['normal']:,}")
        print(f"Redirects:            {stats['redirects']:,}")
        print(f"URLs vazias:          {stats['empty_url']:,}")
        print(f"Títulos vazios:       {stats['empty_title']:,}")

        if errors:
            print(f"\nFALHAS: {len(errors)}")
            for error in errors[:30]:
                print(f"  [ERRO] {error}")

            if len(errors) > 30:
                print(f"  ... mais {len(errors) - 30} falhas")

            return False

        print("\n[OK] Diretório percorrido sem inconsistências detectadas.")
        return True

    except Exception as exc:
        print(f"\n[ERRO] {type(exc).__name__}: {exc}")
        return False

    finally:
        if reader is not None:
            reader.close()


def main():
    files = sorted(ZIM_DIR.glob("*.zim"))

    if not files:
        print(f"[ERRO] Nenhum arquivo ZIM encontrado em {ZIM_DIR}")
        return 2

    print(f"Arquivos encontrados: {len(files)}")

    results = [(path, inspect_zim(path)) for path in files]

    passed = sum(ok for _, ok in results)
    failed = len(results) - passed

    print(f"\n{'=' * 72}")
    print(f"RESUMO: {passed} aprovados; {failed} com falhas.")
    print(f"{'=' * 72}")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())