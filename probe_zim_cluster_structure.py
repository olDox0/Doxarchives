from pathlib import Path
from collections import Counter, defaultdict
import lzma
import struct
import sys
import io

import zstandard as zstd

from src.houses.thoth_engine.zim_reader import ZimReader

ZIM_DIR = Path("data/zim")
MAX_OUTPUT = 512 * 1024 * 1024


def decode_cluster(raw):
    if len(raw) < 2:
        raise ValueError("Cluster pequeno demais")

    info = raw[0]
    codec = info & 0x0F
    extended = bool(info & 0x10)
    width = 8 if extended else 4
    body = raw[1:]

    if codec == 1:
        data = body
    elif codec == 4:
        data = lzma.decompress(body)
    elif codec == 5:
        data = zstd.ZstdDecompressor().decompress(
            body, max_output_size=MAX_OUTPUT
        )
    else:
        raise ValueError(
            f"Codec não suportado: {codec}, info=0x{info:02X}"
        )

    return codec, width, data


def probe_zstd_frames(body):
    dctx = zstd.ZstdDecompressor()

    print(f"  Comprimido: {len(body):,} bytes")

    # Método convencional
    try:
        normal = dctx.decompress(
            body,
            max_output_size=MAX_OUTPUT
        )
        print(f"  decompress(): {len(normal):,} bytes")
    except Exception as exc:
        normal = None
        print(f"  decompress(): ERRO {type(exc).__name__}: {exc}")

    # Leitura de todos os frames concatenados
    try:
        with dctx.stream_reader(
            io.BytesIO(body),
            read_across_frames=True
        ) as stream:
            chunks = []
            total = 0

            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break

                total += len(chunk)
                if total > MAX_OUTPUT:
                    raise ValueError("Limite de saída excedido")

                chunks.append(chunk)

        streamed = b"".join(chunks)
        print(f"  stream_reader(): {len(streamed):,} bytes")
    except Exception as exc:
        streamed = None
        print(
            f"  stream_reader(): ERRO "
            f"{type(exc).__name__}: {exc}"
        )

    # Inspeção individual dos frames
    remaining = body
    frame_count = 0
    frame_sizes = []

    try:
        while remaining and frame_count < 32:
            obj = dctx.decompressobj()
            output = obj.decompress(remaining)

            frame_count += 1
            frame_sizes.append(len(output))

            if not obj.eof:
                print(
                    f"  Frame {frame_count}: EOF não alcançado"
                )
                break

            remaining = obj.unused_data

            if not remaining:
                break

        print(f"  Frames identificados: {frame_count}")
        print(f"  Saídas por frame: {frame_sizes}")
        print(f"  Bytes restantes: {len(remaining):,}")

    except Exception as exc:
        print(
            f"  Inspeção de frames: ERRO "
            f"{type(exc).__name__}: {exc}"
        )

    if normal is not None and streamed is not None:
        print(f"  Saídas idênticas: {normal == streamed}")

def validate_offsets(data, width, referenced):
    if len(data) < width * 2:
        raise ValueError("Dados insuficientes para tabela de offsets")

    if width == 4:
        first = struct.unpack_from("<I", data, 0)[0]
        fmt = "I"
    else:
        first = struct.unpack_from("<Q", data, 0)[0]
        fmt = "Q"

    if first % width:
        raise ValueError(
            f"Primeiro offset não alinhado: {first}, width={width}"
        )

    count_offsets = first // width

    if count_offsets < 2:
        raise ValueError(f"Tabela curta: {count_offsets} offsets")

    if first > len(data):
        raise ValueError(
            f"Tabela ultrapassa dados: tabela={first}, tamanho={len(data)}"
        )

    offsets = struct.unpack_from(
        f"<{count_offsets}{fmt}", data, 0
    )

    if offsets[0] != first:
        raise ValueError(
            f"Offset inicial divergente: {offsets[0]} != {first}"
        )

    if offsets[-1] != len(data):
        raise ValueError(
            f"Offset final divergente: {offsets[-1]} != {len(data)}"
        )

    previous = first

    for index, offset in enumerate(offsets[1:], 1):
        if offset < previous:
            raise ValueError(
                f"Offsets fora de ordem no índice {index}: "
                f"{offset} < {previous}"
            )

        if offset > len(data):
            raise ValueError(
                f"Offset fora dos dados no índice {index}: {offset}"
            )

        previous = offset

    blob_count = count_offsets - 1

    for blob in referenced:
        if not 0 <= blob < blob_count:
            raise ValueError(
                f"Blob referenciado inexistente: {blob}; "
                f"quantidade={blob_count}"
            )

    return blob_count


def inspect(path):
    print(f"\n{'=' * 72}")
    print(f"ARQUIVO: {path}")
    print("=" * 72)

    reader = ZimReader(path)
    stats = Counter()
    refs = defaultdict(list)
    errors = []

    try:
        for entry in reader.iter_entries():
            if not entry["redirect"]:
                refs[entry["cluster"]].append(entry["blob"])

        file_size = path.stat().st_size

        for index in range(reader.cluster_count):
            try:
                start, end = reader._cluster_range(index)
                if index == reader.cluster_count - 1:
                    end = reader.cluster_ptr_pos

                if not (80 <= start < end <= file_size):
                    raise ValueError(
                        f"Intervalo inválido: {start}..{end}"
                    )

                reader.f.seek(start)
                raw = reader.f.read(end - start)

                if len(raw) != end - start:
                    raise ValueError("Leitura incompleta do cluster")


                codec, width, data = decode_cluster(raw)

                if index == reader.cluster_count - 1:
                    first = struct.unpack_from("<I", data, 0)[0]
                    count = first // 4
                    offsets = struct.unpack_from(f"<{count}I", data, 0)

                    payload_end = start + offsets[-1]
                    trailing_start = payload_end
                    trailing = raw[offsets[-1]:]

                    print(f"  Início dos bytes excedentes: {payload_end:,}")
                    print(f"  Tamanho excedente: {len(trailing):,}")
                    print(f"  Primeiros 64 bytes: {trailing[:64].hex(' ')}")
                    print(f"  Últimos 64 bytes: {trailing[-64:].hex(' ')}")
                    print(f"  Bytes zero: {trailing.count(0):,}")
                    print(f"  Percentual zero: {trailing.count(0) / max(1, len(trailing)):.2%}")
                    
                    print("\nINSPEÇÃO DA TABELA FINAL")
                    print(f"  Arquivo: {path.name}")
                    print(f"  Cluster inicial: {start:,}")
                    print(f"  Limite atual: {end:,}")
                    print(f"  Tamanho dos dados: {len(data):,}")
                    print(f"  Primeiro offset: {first:,}")
                    print(f"  Quantidade de offsets: {count:,}")
                    print(f"  Blobs calculados: {count - 1:,}")
                    print(f"  Referências a este cluster: {len(refs.get(index, [])):,}")
                    print(f"  Maior blob referenciado: {max(refs.get(index, [-1]))}")
                    print(f"  Primeiros 8 offsets: {offsets[:8]}")
                    print(f"  Últimos 8 offsets: {offsets[-8:]}")
                    print(f"  Fim indicado pela tabela: {start + offsets[-1]:,}")
                    print(f"  Bytes após esse fim: {len(data) - offsets[-1]:,}")

                    print("\nINSPEÇÃO DAS POSIÇÕES DO CABEÇALHO")

                    for name, value in vars(reader).items():
                        if not any(token in name.lower() for token in (
                            "pos", "ptr", "count", "checksum", "entry"
                        )):
                            continue

                        if isinstance(value, (int, float, str, bool, type(None))):
                            print(f"  {name}: {value}")
                        elif isinstance(value, (list, tuple)):
                            print(
                                f"  {name}: tipo={type(value).__name__}, "
                                f"len={len(value)}, "
                                f"primeiro={value[0] if value else None}, "
                                f"último={value[-1] if value else None}"
                            )
                        else:
                            print(f"  {name}: tipo={type(value).__name__}")

                    print(f"\n  Início dos excedentes: {payload_end:,}")
                    print(f"  Posição no arquivo: {payload_end:,}")
                    print(f"  Cluster inicial: {start:,}")
                    print(f"  Fim indicado pelo blob: {payload_end:,}")
                    print(f"  Limite da tabela de clusters: {reader.cluster_ptr_pos:,}")
                    print(f"  Checksum: {reader.checksum_pos:,}")

                blob_count = validate_offsets(
                    data,
                    width,
                    refs.get(index, [])
                )

                stats["clusters_ok"] += 1
                stats[f"codec_{codec}"] += 1
                stats[f"width_{width}"] += 1
                stats["blobs"] += blob_count
                stats["referenced"] += len(refs.get(index, []))

            except Exception as exc:
                stats["clusters_failed"] += 1
                errors.append(
                    f"Cluster {index}: {type(exc).__name__}: {exc}"
                )

        print(f"Clusters:             {reader.cluster_count:,}")
        print(f"Clusters aprovados:   {stats['clusters_ok']:,}")
        print(f"Clusters reprovados:  {stats['clusters_failed']:,}")
        print(f"Blobs na tabela:      {stats['blobs']:,}")
        print(f"Blobs referenciados:  {stats['referenced']:,}")

        print("\nCOMPRESSION / OFFSET")
        for key in sorted(stats):
            if key.startswith("codec_") or key.startswith("width_"):
                print(f"{key}: {stats[key]:,}")

        if errors:
            print("\nERROS:")
            for error in errors[:30]:
                print("[ERRO]", error)

            if len(errors) > 30:
                print(f"... mais {len(errors) - 30} erros")

        else:
            print("\n[OK] Todas as tabelas de offsets foram validadas.")

        return not errors

    finally:
        reader.close()


def main():
    files = sorted(ZIM_DIR.glob("*.zim"))

    if not files:
        print("[ERRO] Nenhum arquivo ZIM encontrado.")
        return 2

    results = [(path, inspect(path)) for path in files]

    passed = sum(ok for _, ok in results)
    failed = len(results) - passed

    print("\n" + "=" * 72)
    print(f"RESULTADO: {passed} aprovados; {failed} com falhas.")
    print("=" * 72)

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
