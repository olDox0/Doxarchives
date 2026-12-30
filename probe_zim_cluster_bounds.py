from pathlib import Path
import struct

from src.houses.thoth_engine.zim_reader import ZimReader

for path in sorted(Path("data/zim").glob("*.zim")):
    print("\n" + "=" * 72)
    print(path)
    print("=" * 72)

    reader = ZimReader(path)

    try:
        reader.f.seek(reader.cluster_ptr_pos)
        raw = reader.f.read(reader.cluster_count * 8)

        pointers = struct.unpack(
            f"<{reader.cluster_count}Q", raw
        )

        physical = sorted(
            (offset, index) for index, offset in enumerate(pointers)
        )

        print(f"Arquivo:       {path.stat().st_size:,}")
        print(f"Checksum pos:  {reader.checksum_pos:,}")
        print(f"Cluster table: {reader.cluster_ptr_pos:,}")
        print(f"Cluster count: {reader.cluster_count:,}")

        print("\nÚLTIMOS 8 ÍNDICES DA TABELA:")
        for index in range(max(0, len(pointers) - 8), len(pointers)):
            print(f"índice={index:5} offset={pointers[index]:12,}")

        print("\nÚLTIMOS 8 CLUSTERS POR POSIÇÃO FÍSICA:")
        for offset, index in physical[-8:]:
            print(f"índice={index:5} offset={offset:12,}")

        last_index = len(pointers) - 1
        last_start = pointers[last_index]

        next_physical = next(
            (
                offset for offset, index in physical
                if offset > last_start
            ),
            None
        )

        print("\nANÁLISE DO ÚLTIMO ÍNDICE:")
        print(f"Índice:                  {last_index}")
        print(f"Início:                  {last_start:,}")
        print(f"Limite usado atualmente: {reader._cluster_range(last_index)[1]:,}")
        print(
            "Próximo início físico:   "
            f"{next_physical:,}" if next_physical is not None
            else "Próximo início físico:   inexistente"
        )

        if next_physical is not None:
            print(
                f"Extensão física possível: "
                f"{next_physical - last_start:,} bytes"
            )

        print("\nESTRUTURAS DO ARQUIVO:")
        print(f"MIME:          {reader.mime_pos:,}")
        print(f"URL pointers:  {reader.url_ptr_pos:,}")
        print(f"Title index:   {reader.title_idx_pos:,}")
        print(f"Cluster table: {reader.cluster_ptr_pos:,}")
        print(f"Checksum:      {reader.checksum_pos:,}")

    finally:
        reader.close()