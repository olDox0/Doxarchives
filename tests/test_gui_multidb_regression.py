"""Regression tests for Benzaiten multi-database article reads.

All SQLite files are created under pytest's temporary directory. No project
database, ZIM archive, dictionary, or PatternStore is opened or modified.
"""
import sqlite3
import sys
import types

# Benzaiten's native DLL is not required to test the Python routing layer.
# Stub only the window binding before importing ThothWindow.
_core_stub = types.ModuleType("src.houses.benzaiten_gui.core")
_core_stub.BenzaitenWindow = type("BenzaitenWindow", (), {})
_core_stub.DXGUI_ORIGIN = "test-stub"
sys.modules.setdefault("src.houses.benzaiten_gui.core", _core_stub)

from src.houses.benzaiten_gui.thoth_window import ID_SPACE, ThothWindow


def make_db(path, *, article_id=7, title="Example", blob=b"payload", raw_size=7):
    conn = sqlite3.connect(str(path))
    conn.execute(
        """
        CREATE TABLE articles (
            id INTEGER PRIMARY KEY,
            title TEXT,
            path TEXT,
            raw_size INTEGER,
            compressed_content BLOB
        )
        """
    )
    conn.execute(
        "INSERT INTO articles VALUES (?, ?, ?, ?, ?)",
        (article_id, title, "example/path", raw_size, blob),
    )
    conn.commit()
    conn.close()
    return path


def make_window(db_paths, decompressors=None):
    """Build only the state used by the read handlers; skip GUI initialization."""
    window = ThothWindow.__new__(ThothWindow)
    window._db_list = [(path.stem, path) for path in db_paths]
    decompressors = decompressors or [lambda blob: blob.decode("utf-8")] * len(db_paths)
    window._sets = [
        (path.stem, {"_decompress": decompressors[index]})
        for index, path in enumerate(db_paths)
    ]
    return window


def test_encode_decode_global_id_round_trip():
    window = ThothWindow.__new__(ThothWindow)
    global_id = window._encode_id(3, 91)
    assert global_id == 3 * ID_SPACE + 91
    assert window._decode_id(global_id) == (3, 91)


def test_raw_read_routes_to_database_encoded_in_global_id(tmp_path):
    primary = make_db(tmp_path / "primary.db", title="Primary", blob=b"first")
    secondary = make_db(
        tmp_path / "secondary.db", title="Secondary", blob=b"second"
    )
    window = make_window([primary, secondary])

    result = window._h_get_article_raw({"id": ID_SPACE + 7})

    assert result["title"] == "Secondary"
    assert result["content"] == "second"
    assert result["db"] == "secondary"
    assert result["id"] == ID_SPACE + 7


def test_raw_read_returns_not_found_for_missing_article(tmp_path):
    db = make_db(tmp_path / "archive.db")
    window = make_window([db])

    result = window._h_get_article_raw({"id": 999})

    assert result["notice"] == "Artigo não encontrado"
    assert result["content"] == ""
    assert result["raw_size"] == 0


def test_raw_read_rejects_global_id_with_unknown_bank(tmp_path):
    db = make_db(tmp_path / "archive.db")
    window = make_window([db])

    result = window._h_get_article_raw({"id": 2 * ID_SPACE + 7})

    assert result["notice"] == "Identificador de banco inválido"
    assert result["content"] == ""


def test_raw_read_reports_decompression_failure(tmp_path):
    db = make_db(tmp_path / "archive.db", blob=b"broken")

    def broken_decompress(_blob):
        raise ValueError("invalid compressed frame")

    window = make_window([db], [broken_decompress])
    result = window._h_get_article_raw({"id": 7})

    assert "Falha na descompressão" in result["notice"]
    assert "invalid compressed frame" in result["notice"]
    assert result["content"] == ""
    assert result["raw_size"] == 7


def test_structured_article_uses_correct_database_and_decompressor(tmp_path):
    primary = make_db(tmp_path / "primary.db", title="Primary", blob=b"primary")
    secondary = make_db(
        tmp_path / "secondary.db", title="Secondary", blob=b"secondary"
    )
    calls = []

    def decode_primary(blob):
        calls.append(("primary", blob))
        return "Primary body"

    def decode_secondary(blob):
        calls.append(("secondary", blob))
        return "Secondary body"

    window = make_window([primary, secondary], [decode_primary, decode_secondary])
    result = window._h_article({"id": ID_SPACE + 7})

    assert result["title"] == "Secondary"
    assert result["text"] == "Secondary body"
    assert result["db"] == "secondary"
    assert result["id"] == ID_SPACE + 7
    assert calls == [("secondary", b"secondary")]


def test_structured_article_reports_missing_database(tmp_path):
    db = make_db(tmp_path / "archive.db")
    window = make_window([db])

    result = window._h_article({"id": 7, "db": "does-not-exist"})

    assert result == {"error": "banco não encontrado: does-not-exist"}


def test_structured_article_reports_decompression_failure(tmp_path):
    db = make_db(tmp_path / "archive.db", blob=b"broken")

    def broken_decompress(_blob):
        raise ValueError("decoder failure")

    window = make_window([db], [broken_decompress])
    result = window._h_article({"id": 7})

    assert "falha na descompressão" in result["error"]
    assert "decoder failure" in result["error"]


def test_structured_article_reports_missing_record(tmp_path):
    db = make_db(tmp_path / "archive.db")
    window = make_window([db])

    result = window._h_article({"id": 404})

    assert result == {"error": "artigo não encontrado"}
