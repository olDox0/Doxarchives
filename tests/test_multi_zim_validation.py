import sqlite3

import pytest

from src.houses.thoth_engine.multi_zim import validate_database


def create_database(path, articles=()):
    conn = sqlite3.connect(path)

    try:
        conn.execute("""
            CREATE TABLE articles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT UNIQUE,
                title TEXT,
                compressed_content BLOB,
                raw_size INTEGER
            )
        """)

        conn.execute("""
            CREATE VIRTUAL TABLE articles_fts USING fts5(
                title,
                summary,
                content='',
                tokenize='porter unicode61 remove_diacritics 2'
            )
        """)

        for article_path, title, summary in articles:
            cursor = conn.execute(
                """
                INSERT INTO articles(path, title, compressed_content, raw_size)
                VALUES (?, ?, ?, ?)
                """,
                (article_path, title, b"data", 4),
            )

            conn.execute(
                """
                INSERT INTO articles_fts(rowid, title, summary)
                VALUES (?, ?, ?)
                """,
                (cursor.lastrowid, title, summary),
            )

        conn.commit()
    finally:
        conn.close()


def test_valid_database(tmp_path):
    db = tmp_path / "valid.db"
    create_database(
        db,
        [("a", "Alpha", "Texto alpha"), ("b", "Beta", "Texto beta")],
    )

    result = validate_database(db)

    assert result["integrity"] == "ok"
    assert result["articles"] == 2
    assert result["fts_entries"] == 2
    assert result["empty"] is False


def test_valid_empty_database(tmp_path):
    db = tmp_path / "empty.db"
    create_database(db)

    result = validate_database(db)

    assert result["articles"] == 0
    assert result["fts_entries"] == 0
    assert result["empty"] is True


def test_missing_database(tmp_path):
    with pytest.raises(RuntimeError, match="Banco não encontrado"):
        validate_database(tmp_path / "missing.db")


def test_empty_file(tmp_path):
    db = tmp_path / "empty.db"
    db.write_bytes(b"")

    with pytest.raises(RuntimeError, match="Banco vazio"):
        validate_database(db)


def test_missing_tables(tmp_path):
    db = tmp_path / "invalid.db"

    conn = sqlite3.connect(db)
    try:
        conn.execute("CREATE TABLE unrelated (id INTEGER)")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(RuntimeError, match="Tabelas obrigatórias ausentes"):
        validate_database(db)


def test_fts_mismatch(tmp_path):
    db = tmp_path / "mismatch.db"

    # Cria um banco com artigo, mas sem sua entrada correspondente no FTS5.
    conn = sqlite3.connect(db)
    try:
        conn.execute("""
            CREATE TABLE articles (
                id INTEGER PRIMARY KEY,
                path TEXT UNIQUE,
                title TEXT,
                summary TEXT
            )
        """)

        conn.execute("""
            CREATE VIRTUAL TABLE articles_fts USING fts5(
                title,
                summary,
                content='',
                tokenize='porter unicode61 remove_diacritics 2'
            )
        """)

        conn.execute("""
            INSERT INTO articles (id, path, title, summary)
            VALUES (1, 'a', 'Alpha', 'Texto alpha')
        """)

        conn.commit()
    finally:
        conn.close()

    with pytest.raises(RuntimeError, match="Divergência articles/FTS5"):
        validate_database(db)

