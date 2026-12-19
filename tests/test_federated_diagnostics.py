"""Tests for the read-only federated diagnostic helpers."""
import sqlite3

from scripts.diagnose_federated_search import inspect_hades


def test_diagnostic_reports_valid_hades_without_modifying_database(tmp_path):
    db = tmp_path / "valid.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE articles("
        "id INTEGER PRIMARY KEY, path TEXT, title TEXT, "
        "compressed_content BLOB, raw_size INTEGER)"
    )
    conn.execute("CREATE VIRTUAL TABLE articles_fts USING fts5(title, summary)")
    conn.execute(
        "INSERT INTO articles VALUES (1, 'A/Python', 'Python', X'00', 1)"
    )
    conn.execute(
        "INSERT INTO articles_fts(rowid, title, summary) VALUES (1, 'Python', 'language')"
    )
    conn.commit()
    conn.close()
    before = db.read_bytes()

    report = inspect_hades(db, "Python", 10)

    assert report["exists"] is True
    assert report["integrity"] == "ok"
    assert report["schema_ok"] is True
    assert report["fts_query_ok"] is True
    assert report["matches"] == 1
    assert report["error"] is None
    assert db.read_bytes() == before


def test_diagnostic_missing_database_does_not_create_file(tmp_path):
    missing = tmp_path / "absent.db"

    report = inspect_hades(missing, "Python", 10)

    assert report["exists"] is False
    assert report["matches"] is None
    assert "não encontrado" in report["error"]
    assert not missing.exists()
