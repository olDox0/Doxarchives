# src/houses/thoth_engine/zstd_rebuilder.py
# -*- coding: utf-8 -*-

"""
Reconstrução Zstd de bancos Hades.

Preserva:
- IDs
- Paths
- Títulos
- raw_size
- Índice FTS5
- Banco original

Opera exclusivamente sobre uma cópia.
"""

import sqlite3
import time
from pathlib import Path

import zstandard as zstd


def rebuild_zstd(
    source: str,
    output: str,
    source_dict: str,
    target_dict: str,
    level: int = 19,
    batch_size: int = 500,
) -> dict:

    start = time.perf_counter()

    src = Path(source).resolve()
    dst = Path(output).resolve()
    src_dict = Path(source_dict).resolve()
    dst_dict = Path(target_dict).resolve()

    # ========================================
    # 1. Validação dos caminhos
    # ========================================

    if not src.is_file():
        raise FileNotFoundError(src)

    if not src_dict.is_file():
        raise FileNotFoundError(src_dict)

    if not dst_dict.is_file():
        raise FileNotFoundError(dst_dict)

    if src == dst:
        raise ValueError(
            "Origem e destino não podem ser iguais."
        )

    if dst.exists():
        raise FileExistsError(
            f"Destino já existe: {dst}"
        )

    if batch_size < 1:
        raise ValueError(
            "batch_size deve ser maior que zero."
        )

    if not dst.parent.is_dir():
        raise FileNotFoundError(dst.parent)

    # ========================================
    # 2. Carregamento dos dicionários
    # ========================================

    old_dict = zstd.ZstdCompressionDict(
        src_dict.read_bytes()
    )

    new_dict = zstd.ZstdCompressionDict(
        dst_dict.read_bytes()
    )

    old_dctx = zstd.ZstdDecompressor(
        dict_data=old_dict
    )

    new_cctx = zstd.ZstdCompressor(
        level=level,
        dict_data=new_dict,
    )

    new_dctx = zstd.ZstdDecompressor(
        dict_data=new_dict
    )

    # ========================================
    # 3. Backup consistente do SQLite
    # ========================================

    print("=== BACKUP SQLITE ===", flush=True)

    # Criação exclusiva: nunca sobrescrever.
    with dst.open("xb"):
        pass

    source_conn = None
    target_conn = None

    try:
        source_conn = sqlite3.connect(
            src.as_uri() + "?mode=ro",
            uri=True,
        )

        target_conn = sqlite3.connect(dst)

        source_conn.backup(target_conn)

        source_conn.close()
        source_conn = None

        print(f"Cópia criada: {dst}", flush=True)

        # ====================================
        # 4. Estatísticas iniciais
        # ====================================

        total = target_conn.execute(
            "SELECT COUNT(*) FROM articles"
        ).fetchone()[0]

        old_bytes = target_conn.execute("""
            SELECT COALESCE(
                SUM(length(compressed_content)), 0
            )
            FROM articles
        """).fetchone()[0]

        raw_bytes = target_conn.execute("""
            SELECT COALESCE(SUM(raw_size), 0)
            FROM articles
        """).fetchone()[0]

        fts_before = target_conn.execute(
            "SELECT COUNT(*) FROM articles_fts"
        ).fetchone()[0]

        print(f"Artigos: {total}")
        print(f"Nível Zstd: {level}")

        # ====================================
        # 5. Recompressão em lotes
        # ====================================

        print("\n=== RECOMPRESSÃO ===", flush=True)

        processed = 0
        new_bytes = 0
        last_id = None
        next_report = 5000

        while True:

            if last_id is None:
                rows = target_conn.execute("""
                    SELECT id, compressed_content, raw_size
                    FROM articles
                    ORDER BY id
                    LIMIT ?
                """, (batch_size,)).fetchall()

            else:
                rows = target_conn.execute("""
                    SELECT id, compressed_content, raw_size
                    FROM articles
                    WHERE id > ?
                    ORDER BY id
                    LIMIT ?
                """, (
                    last_id,
                    batch_size,
                )).fetchall()

            if not rows:
                break

            updates = []

            for article_id, blob, raw_size in rows:

                try:
                    raw = old_dctx.decompress(blob)

                    if len(raw) != raw_size:
                        raise ValueError(
                            f"raw_size: {len(raw)} != {raw_size}"
                        )

                    compressed = new_cctx.compress(raw)

                    verified = new_dctx.decompress(
                        compressed
                    )

                    if verified != raw:
                        raise ValueError(
                            "Conteúdo divergente após recompressão."
                        )

                except Exception as exc:
                    raise RuntimeError(
                        f"Falha no artigo ID={article_id}: {exc}"
                    ) from exc

                updates.append(
                    (compressed, article_id)
                )

                new_bytes += len(compressed)

            with target_conn:
                target_conn.executemany("""
                    UPDATE articles
                    SET compressed_content = ?
                    WHERE id = ?
                """, updates)

            processed += len(rows)
            last_id = rows[-1][0]

            if processed >= next_report:
                elapsed = time.perf_counter() - start

                print(
                    f"{processed}/{total} | "
                    f"{elapsed:.1f}s",
                    flush=True,
                )

                next_report = (
                    processed // 5000 + 1
                ) * 5000

        # ====================================
        # 6. Validação final
        # ====================================

        print("\n=== VALIDAÇÃO FINAL ===", flush=True)

        integrity = target_conn.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        if integrity != [("ok",)]:
            raise RuntimeError(
                f"SQLite integrity_check: {integrity}"
            )

        count_after = target_conn.execute(
            "SELECT COUNT(*) FROM articles"
        ).fetchone()[0]

        fts_after = target_conn.execute(
            "SELECT COUNT(*) FROM articles_fts"
        ).fetchone()[0]

        if count_after != total:
            raise RuntimeError(
                "Quantidade de artigos divergente."
            )

        if fts_after != fts_before:
            raise RuntimeError(
                "Quantidade de registros FTS divergente."
            )

        if processed != total:
            raise RuntimeError(
                "Nem todos os artigos foram processados."
            )

        # Verificação interna do FTS5.
        with target_conn:
            target_conn.execute("""
                INSERT INTO articles_fts(articles_fts)
                VALUES('integrity-check')
            """)

        elapsed = time.perf_counter() - start

        return {
            "source": str(src),
            "output": str(dst),
            "source_dict": str(src_dict),
            "target_dict": str(dst_dict),
            "level": level,
            "articles": processed,
            "raw_bytes": raw_bytes,
            "old_bytes": old_bytes,
            "new_bytes": new_bytes,
            "fts_before": fts_before,
            "fts_after": fts_after,
            "elapsed": elapsed,
        }

    except Exception:
        print(
            "\n[ERRO] Reconstrução interrompida.",
            flush=True,
        )

        print(
            f"A cópia parcial pode permanecer em: {dst}",
            flush=True,
        )

        raise

    finally:
        if source_conn is not None:
            source_conn.close()

        if target_conn is not None:
            target_conn.close()