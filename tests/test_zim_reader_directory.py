import io
import struct

import pytest

from src.houses.thoth_engine.zim_reader import ZimReader


def _directory_reader(entries):
    """Build a reader over synthetic directory entries without a full ZIM file."""
    payload = bytearray(b"\x00" * 16)
    pointers = []

    for entry in entries:
        pointers.append(len(payload))
        payload.extend(entry)

    reader = ZimReader.__new__(ZimReader)
    reader.f = io.BytesIO(payload)
    reader._entry_ptrs = tuple(pointers)
    reader.entry_count = len(pointers)
    reader.mimes = [b"text/html"]
    return reader


def _normal_entry(
    *,
    mime=0,
    param_length=0,
    namespace=ord("A"),
    revision=1,
    cluster=2,
    blob=3,
    url="A/Page",
    title="Page title",
):
    return (
        struct.pack("<HBBI", mime, param_length, namespace, revision)
        + struct.pack("<II", cluster, blob)
        + url.encode("utf-8")
        + b"\x00"
        + title.encode("utf-8")
        + b"\x00"
    )


def _redirect_entry(
    *,
    param_length=0,
    namespace=ord("A"),
    revision=2,
    target=0,
    url="A/Alias",
    title="",
):
    return (
        struct.pack("<HBBI", 0xFFFF, param_length, namespace, revision)
        + struct.pack("<I", target)
        + url.encode("utf-8")
        + b"\x00"
        + title.encode("utf-8")
        + b"\x00"
    )


def test_iter_entries_reads_full_eight_byte_header_and_normal_entry():
    reader = _directory_reader([
        _normal_entry(
            param_length=0,
            namespace=ord("A"),
            revision=0x12345678,
            cluster=17,
            blob=29,
            url="A/Entrada",
            title="Título correto",
        )
    ])

    try:
        entry = next(reader.iter_entries())
    finally:
        reader.close()

    assert entry == {
        "redirect": False,
        "mime": 0,
        "mime_str": "text/html",
        "cluster": 17,
        "blob": 29,
        "url": "A/Entrada",
        "title": "Título correto",
        "param_length": 0,
        "namespace": ord("A"),
        "revision": 0x12345678,
    }


def test_iter_entries_preserves_redirect_target_and_allows_empty_title():
    reader = _directory_reader([
        _redirect_entry(
            namespace=ord("A"),
            revision=42,
            target=7,
            url="A/Apelido",
            title="",
        )
    ])

    try:
        entry = next(reader.iter_entries())
    finally:
        reader.close()

    assert entry["redirect"] is True
    assert entry["target"] == 7
    assert entry["url"] == "A/Apelido"
    assert entry["title"] == ""
    assert entry["namespace"] == ord("A")
    assert entry["revision"] == 42


def test_iter_entries_does_not_shift_url_or_title_when_title_is_empty():
    reader = _directory_reader([
        _normal_entry(url="A/Aalborg", title="")
    ])

    try:
        entry = next(reader.iter_entries())
    finally:
        reader.close()

    assert entry["url"] == "A/Aalborg"
    assert entry["title"] == ""


def test_iter_entries_rejects_truncated_fixed_header():
    reader = _directory_reader([b"\x00\x00\x00"])
    try:
        with pytest.raises(ValueError, match="cabeçalho"):
            list(reader.iter_entries())
    finally:
        reader.close()


def test_iter_entries_rejects_unterminated_directory_strings():
    entry = (
        struct.pack("<HBBI", 0, 0, ord("A"), 1)
        + struct.pack("<II", 0, 0)
        + b"A/unterminated"
    )
    reader = _directory_reader([entry])

    try:
        with pytest.raises(ValueError, match="string C não terminada"):
            list(reader.iter_entries())
    finally:
        reader.close()
