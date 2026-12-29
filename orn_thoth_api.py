# -*- coding: utf-8 -*-
"""
Busca de um banco Hades para o ORN (contrato de engine/tools/thoth_bridge.py).

Fica na raiz do Doxarchives e não altera nenhum arquivo nem o banco.
  entrada (stdin):  {"query": "...", "limit": 3}
  saída   (stdout): {"results": [{"title","path","passage","score","source"}]}

Teste:  echo {"query": "reverse list"} | python orn_thoth_api.py --db data\\thoth_sap.db

Limite conhecido: o índice só tem o título e as 300 primeiras palavras de cada
artigo. O trecho devolvido pode vir de qualquer parte dele, mas um artigo cujos
termos só aparecem depois disso não é encontrado.
"""
import argparse
import html
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

import zstandard as zstd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

PASSAGE_CHARS = 500
TOKEN = re.compile(r"[A-Za-z0-9À-ÿ_]+")
STOPWORDS = frozenset("""
a an and are as at be by can could do does for from how i if in is it its me my of on or
should that the there this to use used using was what when where which who why will with
would you your
ao aos as com como da das de do dos e é em eu faço fazer me meu na nas no nos o os
ou para por porque pra qual quais quando que se um uma usar uso
""".split())


def terms_of(query: str) -> list[str]:
    words = [w.lower() for w in TOKEN.findall(query or "")]
    useful = [w for w in words if len(w) > 1 and w not in STOPWORDS]
    return list(dict.fromkeys(useful or words))[:10]


def stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s", "e"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def candidates(conn, terms: list[str], wanted: int) -> list[int]:
    """Primeiro exige todos os termos; se faltar resultado, aceita qualquer um."""
    ids: list[int] = []
    for joiner in (" AND ", " OR "):
        match = joiner.join('"%s"' % t for t in terms)
        rows = conn.execute(
            "SELECT rowid FROM articles_fts WHERE articles_fts MATCH ? "
            "ORDER BY bm25(articles_fts, 10.0, 1.0) LIMIT ?", (match, wanted)).fetchall()
        ids += [r[0] for r in rows if r[0] not in ids]
        if len(ids) >= wanted:
            break
    return ids[:wanted]


def plain_text(content: str) -> str:
    if re.search(r"<(html|body|div|p|h[1-6]|table|ul|span)\b", content, re.I):
        content = re.sub(r"(?is)<(script|style)\b.*?</\1\s*>|<!--.*?-->", " ", content)
        content = re.sub(r"(?i)</?(p|div|br|li|tr|h[1-6]|pre|table|ul|ol)\b[^>]*>", "\n", content)
        content = html.unescape(re.sub(r"<[^>]+>", "", content))
    return content


def best_passage(text: str, terms: list[str]) -> tuple[str, int]:
    """Janela de frases, até PASSAGE_CHARS, que cobre mais termos da pergunta."""
    units: list[str] = []
    for piece in re.split(r"(?<=[.!?])\s+|\n+", text):
        piece = " ".join(piece.split())
        while piece:
            units.append(piece[:PASSAGE_CHARS])
            piece = piece[PASSAGE_CHARS:]
    patterns = [re.compile(r"\b" + re.escape(stem(t)), re.I) for t in terms]
    found = [[len(p.findall(u)) for p in patterns] for u in units]

    best, best_key = "", (-1, -1)
    for start in range(len(units)):
        end, size = start, 0
        while end < len(units) and size + len(units[end]) + (end > start) <= PASSAGE_CHARS:
            size += len(units[end]) + (end > start)
            end += 1
        columns = list(zip(*found[start:end]))
        key = (sum(1 for c in columns if any(c)), sum(map(sum, columns)))
        if key > best_key:
            best, best_key = " ".join(units[start:end]), key
    return best, max(best_key[0], 0)


def search(db: Path, dict_path: Path | None, query: str, limit: int) -> list[dict]:
    terms = terms_of(query)
    if not terms or limit <= 0:
        return []
    from src.houses.thoth_engine.pattern_codec import decompress

    if dict_path:
        dctx = zstd.ZstdDecompressor(dict_data=zstd.ZstdCompressionDict(dict_path.read_bytes()))
    else:
        dctx = zstd.ZstdDecompressor()

    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=5.0)
    try:
        found, errors = [], []
        for order, rowid in enumerate(candidates(conn, terms, max(limit * 4, 12))):
            row = conn.execute("SELECT path, title, compressed_content FROM articles WHERE id = ?",
                               (rowid,)).fetchone()
            if not row:
                continue
            path, title, blob = row
            try:
                text = plain_text(decompress(blob, dctx))
            except Exception as exc:  # noqa: BLE001 - um artigo ruim não derruba a busca
                errors.append(f"{path}: {exc}")
                continue
            passage, _ = best_passage(text, terms)
            # termo no título também conta para a ordem
            covered = sum(1 for t in terms
                          if re.search(r"\b" + re.escape(stem(t)), f"{title} {passage}", re.I))
            found.append((-covered, order, title or "", path or "", passage))
    finally:
        conn.close()
    if errors:
        print(f"{len(errors)} artigo(s) ilegível(is), ex.: {errors[0]}", file=sys.stderr)
        if not found:
            raise SystemExit(f"nenhum artigo pôde ser lido (dicionário certo?): {errors[0]}")
    found.sort()
    top = found[:limit]
    return [{"title": title, "path": path, "passage": passage,
             "score": round(1.0 - i / len(top), 3), "source": db.stem}
            for i, (_, _, title, path, passage) in enumerate(top)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--dict", dest="dict_path", help="dicionário .zdict (padrão: ao lado do banco)")
    args = ap.parse_args()

    db = Path(args.db)
    if not db.is_file():  # sqlite criaria um banco vazio
        print(f"banco não encontrado: {db.resolve()}", file=sys.stderr)
        return 2
    if args.dict_path:
        dict_path = Path(args.dict_path)
    else:
        near = sorted(db.parent.glob("*.zdict")) or sorted((db.parent / "dicts").glob("*.zdict"))
        dict_path = near[0] if near else None
    patterns = db.parent / "thoth_patterns.ptst"
    if patterns.is_file():
        os.environ.setdefault("THOTH_PATTERN_STORE", str(patterns.resolve()))

    request = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    real_stdout, sys.stdout = sys.stdout, sys.stderr  # avisos do THOTH não sujam o JSON
    results = search(db, dict_path, str(request.get("query", "")), int(request.get("limit", 3)))
    sys.stdout = real_stdout
    sys.stdout.buffer.write(json.dumps({"results": results}, ensure_ascii=False).encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
