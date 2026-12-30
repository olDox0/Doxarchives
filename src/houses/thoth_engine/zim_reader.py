# src/houses/thoth_engine/zim_reader.py
# -*- coding: utf-8 -*-
"""
ZimReader — Leitor nativo do formato ZIM (spec v5/v6), Python puro.
Lê o DIRETÓRIO OFICIAL (header → mime list → url ptrs → entries) e os
clusters via clusterPtrPos, extraindo BLOB A BLOB pela tabela de offsets.
Substitui a caça cega a magic numbers (que evaporava/corrompia artigos).
"""
import struct
import zstandard as zstd

ZIM_MAGIC = 0x044D495A

class ZimReader:
    def __init__(self, path):
        self.path = path
        self.f = open(path, "rb")
        head = self.f.read(80)
        (magic,) = struct.unpack_from("<I", head, 0)
        if magic != ZIM_MAGIC:
            raise ValueError(f"magic inválido: 0x{magic:08X}")
        self.major, self.minor = struct.unpack_from("<HH", head, 4)
        (self.entry_count, self.cluster_count) = struct.unpack_from("<II", head, 24)
        (self.url_ptr_pos, self.title_idx_pos,
         self.cluster_ptr_pos, self.mime_pos) = struct.unpack_from("<QQQQ", head, 32)
        (self.main_page,) = struct.unpack_from("<I", head, 64)
        (self.checksum_pos,) = struct.unpack_from("<Q", head, 72)
        self.mimes = self._parse_mimes()
        self._entry_ptrs = None

    def _parse_mimes(self):
        self.f.seek(self.mime_pos)
        mimes = []
        while True:
            buf = b""
            while True:
                c = self.f.read(1)
                if c in (b"", b"\x00"):
                    break
                buf += c
            if not buf:
                break
            mimes.append(buf)
        return mimes

    def mime_str(self, idx):
        if 0 <= idx < len(self.mimes):
            return self.mimes[idx].decode("utf-8", "ignore")
        return f"?{idx}"

    def entry_ptrs(self):
        if self._entry_ptrs is None:
            self.f.seek(self.url_ptr_pos)
            self._entry_ptrs = struct.unpack(
                f"<{self.entry_count}Q", self.f.read(8 * self.entry_count))
        return self._entry_ptrs

    def _read_exact(self, size, field):
        """Lê exatamente *size* bytes ou rejeita uma entrada truncada."""
        data = self.f.read(size)
        if len(data) != size:
            raise ValueError(
                f"entrada ZIM truncada ao ler {field}: "
                f"esperados {size} bytes, recebidos {len(data)}"
            )
        return data

    def _read_cstr(self):
        out = bytearray()
        while True:
            c = self.f.read(1)
            if c == b"\x00":
                return out.decode("utf-8", "ignore")
            if c == b"":
                raise ValueError("string C não terminada na entrada ZIM")
            out += c

    def iter_entries(self):
        """Percorre entradas e redirects do diretório ZIM v5/v6."""
        for p in self.entry_ptrs():
            self.f.seek(p)

            # Directory entry: mimetype(2), parameter_length(1),
            # namespace(1), revision(4). Total fixo: 8 bytes.
            mt, param_length, namespace, revision = struct.unpack(
                "<HBBI", self._read_exact(8, "cabeçalho")
            )

            if mt == 0xFFFF:  # redirect entry
                (target,) = struct.unpack(
                    "<I", self._read_exact(4, "índice do redirect")
                )
                url = self._read_cstr()
                title = self._read_cstr()
                yield {
                    "redirect": True,
                    "target": target,
                    "url": url,
                    "title": title,
                    "param_length": param_length,
                    "namespace": namespace,
                    "revision": revision,
                }
                continue

            cluster, blob = struct.unpack(
                "<II", self._read_exact(8, "índices cluster/blob")
            )
            url = self._read_cstr()
            title = self._read_cstr()
            yield {
                "redirect": False,
                "mime": mt,
                "mime_str": self.mime_str(mt),
                "cluster": cluster,
                "blob": blob,
                "url": url,
                "title": title,
                "param_length": param_length,
                "namespace": namespace,
                "revision": revision,
            }

    def _cluster_range(self, idx):
        self.f.seek(self.cluster_ptr_pos + idx * 8)
        (start,) = struct.unpack("<Q", self.f.read(8))
        if idx + 1 < self.cluster_count:
            (end,) = struct.unpack("<Q", self.f.read(8))
        else:
            self.f.seek(0, 2)
            end = min(self.f.tell(), self.checksum_pos or self.f.tell())
        return start, end

    def cluster_blobs(self, idx):
        start, end = self._cluster_range(idx)
        self.f.seek(start)
        raw = self.f.read(end - start)
        if not raw:
            return []
        body = raw[1:]
        # The final cluster may be followed by unrelated ZIM structures.
        # For an uncompressed cluster, the offset table gives its exact end.
        if idx == self.cluster_count - 1 and (raw[0] & 0x0F) in (0, 1):
            width = 8 if raw[0] & 0x10 else 4
            fmt = "<Q" if width == 8 else "<I"
            if len(body) < width:
                raise ValueError("tabela de offsets do último cluster truncada")
            table_size = struct.unpack_from(fmt, body, 0)[0]
            if table_size < 2 * width or table_size % width or table_size > len(body):
                raise ValueError("tabela de offsets do último cluster inválida")
            end_offset = struct.unpack_from(fmt, body, table_size - width)[0]
            if not table_size <= end_offset <= len(body):
                raise ValueError("fim do último cluster inválido")
            body = body[:end_offset]
        if body[:4] == b"\x28\xb5\x2f\xfd":            # zstd
            data = zstd.ZstdDecompressor().decompress(
                body, max_output_size=512 * 1024 * 1024)
        elif (raw[0] & 0x0F) in (0, 1):                 # sem compressão
            data = body
        else:                                           # lzma (ZIMs antigos)
            try:
                import lzma
                data = lzma.decompress(body)
            except Exception:
                return []
        return self._split_blobs(data)

    @staticmethod
    def _split_blobs(data):
        """Parseia a tabela de offsets do cluster (4 ou 8 bytes, auto-detect)."""
        if len(data) < 8:
            return [data]
        width = 0
        (o4,) = struct.unpack_from("<I", data, 0)
        if o4 % 4 == 0 and o4 >= 8 and (o4 // 4) * 4 <= len(data):
            offs = struct.unpack_from(f"<{o4 // 4}I", data, 0)
            if offs[-1] == len(data):
                width, n = 4, o4 // 4
        if not width:
            (o8,) = struct.unpack_from("<Q", data, 0)
            if o8 % 8 == 0 and o8 >= 16 and (o8 // 8) * 8 <= len(data):
                offs = struct.unpack_from(f"<{o8 // 8}Q", data, 0)
                if offs[-1] == len(data):
                    width, n = 8, o8 // 8
        if not width:
            return [data]
        return [data[offs[i]:offs[i + 1]] for i in range(n - 1)]

    def close(self):
        try:
            self.f.close()
        except Exception:
            pass