"""Regression: a raw final cluster can be followed by other ZIM structures."""
import io
import struct

import pytest

from src.houses.thoth_engine.zim_reader import ZimReader


def make_reader(width=4, end_override=None):
    fmt = "<I" if width == 4 else "<Q"
    payload = b"hello"
    table_size = 2 * width
    end = table_size + len(payload) if end_override is None else end_override
    cluster = bytes([1 | (0x10 if width == 8 else 0)])
    cluster += struct.pack(fmt, table_size) + struct.pack(fmt, end) + payload
    trailing = b"unrelated ZIM structure" * 10
    ptr_pos = len(cluster) + len(trailing)
    reader = ZimReader.__new__(ZimReader)
    reader.f = io.BytesIO(cluster + trailing + struct.pack("<Q", 0))
    reader.cluster_count = 1
    reader.cluster_ptr_pos = ptr_pos
    reader.checksum_pos = ptr_pos + 8
    return reader


@pytest.mark.parametrize("width", [4, 8])
def test_final_raw_cluster_excludes_trailing_structures(width):
    reader = make_reader(width)
    assert reader.cluster_blobs(0) == [b"hello"]


@pytest.mark.parametrize("end", [0, 7, 10000])
def test_final_raw_cluster_rejects_invalid_end(end):
    reader = make_reader(end_override=end)
    with pytest.raises(ValueError, match="fim do último cluster"):
        reader.cluster_blobs(0)
