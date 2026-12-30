from pathlib import Path
from src.houses.thoth_engine.zim_reader import ZimReader
from src.houses.thoth_engine.extractor import ZIMExtractor

ZIM_DIR = Path("data/zim")

for path in sorted(ZIM_DIR.glob("*.zim")):
    print(f"\n{'=' * 65}")
    print(f"ZIM: {path.name}")
    print(f"Tamanho: {path.stat().st_size:,} bytes")

    reader = None

    try:
        reader = ZimReader(str(path))

        print(f"Versão: {reader.major}.{reader.minor}")
        print(f"Entradas: {reader.entry_count:,}")
        print(f"Clusters: {reader.cluster_count:,}")
        print(f"MIMEs: {len(reader.mimes)}")

        # Lê somente os primeiros cinco registros do diretório.
        reader.f.seek(reader.url_ptr_pos)

        for i in range(min(5, reader.entry_count)):
            ptr = int.from_bytes(reader.f.read(8), "little")
            reader.f.seek(ptr)

            mime = int.from_bytes(reader.f.read(2), "little")
            reader.f.read(1 + 1 + 4)

            if mime == 0xFFFF:
                target = int.from_bytes(reader.f.read(4), "little")
                url = reader._read_cstr()
                title = reader._read_cstr()
                print(f"REDIRECT: {title} | {url} -> {target}")
            else:
                cluster = int.from_bytes(reader.f.read(4), "little")
                blob = int.from_bytes(reader.f.read(4), "little")
                url = reader._read_cstr()
                title = reader._read_cstr()
                print(
                    f"ENTRY: {title} | {url} "
                    f"| MIME={reader.mime_str(mime)} "
                    f"| cluster={cluster} blob={blob}"
                )

            reader.f.seek(reader.url_ptr_pos + (i + 1) * 8)

        # Amostra limitada: três primeiros clusters.
        for idx in range(min(3, reader.cluster_count)):
            blobs = reader.cluster_blobs(idx)
            html_count = sum(
                1 for blob in blobs
                for _ in ZIMExtractor._html_docs(blob)
            )
            print(
                f"CLUSTER {idx}: "
                f"blobs={len(blobs)} | HTML={html_count}"
            )

        print("[OK] Leitura estrutural concluída.")

    except Exception as exc:
        print(f"[ERRO] {type(exc).__name__}: {exc}")

    finally:
        if reader is not None:
            reader.close()