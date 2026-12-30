import sqlite3

import pytest

from src.houses.thoth_engine.hades_indexer_v8 import HadesIndexerV8


@pytest.fixture
def indexer(tmp_path):
    obj = HadesIndexerV8.__new__(HadesIndexerV8)
    obj.db_path = str(tmp_path / "recovery.db")
    obj._current_batch = []
    obj._telemetry = {
        "batches": 0,
        "db_write_time": 0.0,
    }
    obj._init_schema()
    return obj


def article(path, title, content):
    return (
        path,
        title,
        content.encode("utf-8"),
        content,
        len(content.encode("utf-8")),
    )


def article_paths(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return [
            row[0]
            for row in conn.execute(
                "SELECT path FROM articles ORDER BY path"
            )
        ]
    finally:
        conn.close()


def search(db_path, term):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(
            """
            SELECT rowid FROM articles_fts
            WHERE articles_fts MATCH ?
            """,
            (term,),
        ).fetchall()
    finally:
        conn.close()


def test_fts_failure_and_recovery(indexer, monkeypatch):
    # Primeiro batch confirmado.
    indexer._current_batch = [
        article("a", "Original", "primeiro"),
    ]
    indexer.flush_to_hades()

    # Segundo batch ainda pendente.
    pending = [
        article("b", "Segundo", "segundo"),
        article("c", "Terceiro", "terceiro"),
    ]
    indexer._current_batch = pending.copy()

    real_connect = sqlite3.connect

    def failing_connect(*args, **kwargs):
        conn = real_connect(*args, **kwargs)

        def authorize(action, arg1, arg2, db, trigger):
            if (
                action == sqlite3.SQLITE_INSERT
                and arg1 == "articles_fts"
            ):
                return sqlite3.SQLITE_DENY

            return sqlite3.SQLITE_OK

        conn.set_authorizer(authorize)
        return conn

    # Injeta a falha somente durante o segundo batch.
    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", failing_connect)

        with pytest.raises(sqlite3.DatabaseError):
            indexer.flush_to_hades()

    # O batch anterior deve permanecer intacto.
    assert article_paths(indexer.db_path) == ["a"]
    assert search(indexer.db_path, "primeiro")

    # O batch com falha deve ser totalmente revertido.
    assert not search(indexer.db_path, "segundo")
    assert not search(indexer.db_path, "terceiro")

    # Os dados pendentes devem continuar em memória.
    assert indexer._current_batch == pending
    assert indexer._telemetry["batches"] == 1

    # Reexecuta o batch sem a falha induzida.
    indexer.flush_to_hades()

    assert article_paths(indexer.db_path) == ["a", "b", "c"]
    assert search(indexer.db_path, "primeiro")
    assert search(indexer.db_path, "segundo")
    assert search(indexer.db_path, "terceiro")

    assert indexer._current_batch == []
    assert indexer._telemetry["batches"] == 2

    # Verifica integridade após recuperação.
    conn = sqlite3.connect(indexer.db_path)
    try:
        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone() == ("ok",)

        conn.execute("""
            INSERT INTO articles_fts(articles_fts)
            VALUES ('integrity-check')
        """)
        conn.commit()
    finally:
        conn.close()