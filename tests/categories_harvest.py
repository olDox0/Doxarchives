# tests/categories_harvest.py
# -*- coding: utf-8 -*-
"""
HARVEST DE CATEGORIAS + TÍTULO REAL — enriquecimento do banco (sem rebuild).
============================================================================
Lê o HTML cru do ZIM via KiwixExtractor (zimdump), extrai por artigo:
  • categorias reais  (bloco catlinks: <a title="Category:X">X</a>)
  • título real       (<h1 id=firstHeading> / <title> sem sufixo wiki)
e popula o banco com ALTER TABLE + UPDATE.

CASAMENTO (a armadilha desta rodada):
  O path do kiwix  = "A/Oxide.html"   (rel_path no dump do zimdump)
  O path do banco  = "off_65999412_8335"  (offset do extractor NATIVO)
  → NÃO casam. O rebuild-zstd usou o extractor nativo, não o kiwix.
  Portanto o casamento é por TÍTULO: constrói-se um mapa
     { norm(_extract_title(clean_text)) : id }  descomprimindo o banco 1×,
  e cada artigo do kiwix é casado por norm(harvest_title(html)).
  O UPDATE é por id (PK), nunca por path.

O --dry-run NÃO grava: prova o casamento (taxa + termômetro + amostras dos
dois lados) para que o olho decida antes de qualquer UPDATE. Ma'at.

Uso:
  python tests/categories_harvest.py --zim data/zim/<arquivo>.zim --dry-run
  python tests/categories_harvest.py --zim data/zim/<arquivo>.zim           # grava
"""
import re
import sys
import sqlite3
import argparse
from pathlib import Path

from src.houses.thoth_engine.extractor_kiwix import KiwixExtractor

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from utils.doxcolors import Fore, Style
    G, R, Y, C, W, D, RST = (Fore.GREEN, Fore.RED, Fore.YELLOW, Fore.CYAN,
                             Fore.WHITE, getattr(Fore, "DIM", ""), Style.RESET_ALL)
    B = Style.BRIGHT
except Exception:
    G = R = Y = C = W = D = RST = B = ""

DB = ROOT / "data" / "thoth_zstd_v8.db"

# ── extração do HTML cru (validada no teste_categories_html.py) ────────────
_CATLINK_TITLE_RE = re.compile(r'title="Category:([^"]+)"', re.I)
_CATLINK_HREF_RE = re.compile(r'href="[^"]*?Category:([^"#]+)"', re.I)
_FIRSTHEADING_RE = re.compile(r'<h1[^>]*id=["\']firstHeading["\'][^>]*>(.*?)</h1>', re.I | re.S)
_TITLE_TAG_RE = re.compile(r'<title>(.*?)</title>', re.I | re.S)
_TAG_STRIP_RE = re.compile(r'<[^>]+>')
_WIKI_SUFFIX_RE = re.compile(r'\s*[-–—]\s*(Wikipedia|Wikipédia).*$')


def harvest_categories_from_html(html: str) -> list:
    if not html:
        return []
    cats = _CATLINK_TITLE_RE.findall(html) or _CATLINK_HREF_RE.findall(html)
    seen, out = set(), []
    for c in cats:
        c = _TAG_STRIP_RE.sub("", c).strip()
        if c and c.lower() not in seen:
            seen.add(c.lower())
            out.append(c)
    return out


def harvest_title_from_html(html: str) -> str:
    if not html:
        return ""
    m = _FIRSTHEADING_RE.search(html)
    if m:
        t = _TAG_STRIP_RE.sub("", m.group(1)).strip()
        if t:
            return t
    m = _TITLE_TAG_RE.search(html)
    if m:
        t = _TAG_STRIP_RE.sub("", m.group(1)).strip()
        t = _WIKI_SUFFIX_RE.sub("", t).strip()
        if t:
            return t
    return ""


def categories_to_pipe(cats: list) -> str:
    if not cats:
        return ""
    return "|" + "|".join(c.strip() for c in cats if c.strip()) + "|"


def _norm(s: str) -> str:
    """Chave de casamento: lowercase + colapsa whitespace. Sem sufixo wiki
    (o harvest_title já tira; o _extract_title do clean_text nunca o teve)."""
    return " ".join((s or "").lower().split())


# ── iteração do ZIM via API REAL do extractor_kiwix ───────────────────────
def iter_zim_articles(zim_path: str):
    """
    Itera os artigos do ZIM via ZIMExtractor nativo (varredura de magic bytes Zstd).
    O path é 'off_{offset}_{count}' — casa diretamente com o banco.
    """
    from src.houses.thoth_engine.extractor import ZIMExtractor
    
    extractor = ZIMExtractor(zim_path)
    for article in extractor.yield_articles():
        yield article['path'], article['html']
        
# ── schema (idempotente) ──────────────────────────────────────────────────
def ensure_columns(conn: sqlite3.Connection):
    cols = {row[1] for row in conn.execute("PRAGMA table_info(articles)")}
    added = []
    if "real_title" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN real_title TEXT")
        added.append("real_title")
    if "categories" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN categories TEXT")
        added.append("categories")
    conn.commit()
    return added


# ── harvest ───────────────────────────────────────────────────────────────
def harvest(zim_path: str, dry_run: bool = False) -> int:
    if not Path(zim_path).exists():
        print(f"{R}❌ ZIM não encontrado: {zim_path}{RST}"); return 1
    if not DB.exists():
        print(f"{R}❌ banco não encontrado: {DB}{RST}"); return 1

    # importa _extract_title do handlers (fonte única — não reimplementa)
    from src.houses.benzaiten_gui.handlers import _extract_title
    from src.houses.thoth_engine.searcher import NexusSearcher

    modo = (Y + "DRY-RUN (não grava)" + RST) if dry_run else (G + "GRAVAR" + RST)
    print(f"\n{C}🌾 HARVEST DE CATEGORIAS + TÍTULO REAL{RST}")
    print(f"{D}   ZIM  : {Path(zim_path).name}{RST}")
    print(f"{D}   banco: {DB.name}{RST}")
    print(f"{D}   modo : {modo}{RST}\n")

    searcher = NexusSearcher(str(DB))
    conn = searcher.conn

    # ── FASE 1: mapa título_normalizado -> id (descomprime o banco 1×) ────
    print(f"{C}  [1/2] construindo mapa de títulos do banco…{RST}")
    title_to_id = {}
    n_bank = n_bank_notitle = 0
    for row in conn.execute("SELECT id, compressed_content FROM articles"):
        n_bank += 1
        try:
            raw = searcher.dctx.decompress(row["compressed_content"]) \
                       .decode("utf-8", "ignore")
        except Exception:
            n_bank_notitle += 1
            continue
        k = _norm(_extract_title(raw))
        if not k:
            n_bank_notitle += 1
            continue
        title_to_id.setdefault(k, row["id"])      # primeiro vence (colisão ~0)
    print(f"{D}        artigos no banco      : {n_bank:,}{RST}")
    print(f"{D}        títulos únicos no mapa: {len(title_to_id):,}  "
          f"(sem título extraível: {n_bank_notitle:,}){RST}\n")

    if not dry_run:
        added = ensure_columns(conn)
        if added:
            print(f"{G}        + colunas adicionadas: {added}{RST}")

    # ── FASE 2: itera o ZIM, extrai, casa por path (primário) + título (fallback) ──
    print(f"{C}  [2/2] extraindo do ZIM via ZIMExtractor nativo…{RST}")
    total_k = with_cat = matched_by_path = matched_by_title = 0
    updates = []
    sample_match = []
    sample_nomatch = []

    for path_k, html in iter_zim_articles(zim_path):
        total_k += 1
        title_raw = harvest_title_from_html(html)
        cats = harvest_categories_from_html(html)
        if cats:
            with_cat += 1

        # Casamento primário: path (chave primária do banco)
        bid = None
        row = conn.execute("SELECT id FROM articles WHERE path = ?", (path_k,)).fetchone()
        if row:
            bid = row['id']
            matched_by_path += 1
        else:
            # Fallback: título normalizado
            k = _norm(title_raw)
            bid = title_to_id.get(k)
            if bid:
                matched_by_title += 1

        if bid is None:
            if len(sample_nomatch) < 12 and title_raw:
                sample_nomatch.append((path_k, title_raw))
            continue

        pipe = categories_to_pipe(cats)
        updates.append({
            "id": bid,
            "real_title": title_raw or None,
            "categories": pipe or None,
        })
        if len(sample_match) < 6 and cats:
            sample_match.append((title_raw, cats))

    matched = matched_by_path + matched_by_title
    distinct_bids = len({u["id"] for u in updates})  # ids do banco que receberão update
    bank_sem_par = n_bank - distinct_bids            # artigos do banco SEM par no ZIM
    cov = (matched / n_bank * 100) if n_bank else 0.0

    print(f"{C}{'═' * 66}{RST}")
    print(f"{W}  RESUMO DO CASAMENTO{RST}")
    print(f"{D}  artigos do banco SEM par  : {bank_sem_par:,}  (esperado: 0){RST}")
    print(f"{D}  artigos no banco          : {n_bank:,}{RST}")
    print(f"{D}  html iterados no ZIM      : {total_k:,}{RST}")
    print(f"{D}  ↳ com categorias          : {with_cat:,}{RST}")
    print(f"  {G if cov > 90 else Y}casados (ZIM→banco)       : {matched:,}  ({cov:.1f}% do banco){RST}")
    print(f"{D}    ↳ por path (primário)   : {matched_by_path:,}{RST}")
    print(f"{D}    ↳ por título (fallback) : {matched_by_title:,}{RST}")
    print(f"{C}{'─' * 66}{RST}")

    print(f"{W}  AMOSTRAS — casados (título → categorias):{RST}")
    if sample_match:
        for t, cs in sample_match:
            print(f"     {G}✔{RST} {W}{t}{RST}  {C}{cs}{RST}")
    else:
        print(f"     {D}(nenhum casado com categorias){RST}")

    print(f"{W}  AMOSTRAS — não-casados do kiwix (o olho decide):{RST}")
    if sample_nomatch:
        for t in sample_nomatch:
            print(f"     {D}·{RST} {Y}{t}{RST}")
    else:
        print(f"     {D}(todos os html do kiwix casaram){RST}")

    if not dry_run:
        print(f"{C}{'─' * 66}{RST}")
        n_target = len(updates)
        conn.executemany(
            "UPDATE articles SET real_title=:real_title, "
            "categories=:categories WHERE id=:id",
            updates,
        )
        conn.commit()
        # rowcount de executemany NÃO é confiável no sqlite3 (indefinido p/ lote).
        # Medimos o estado REAL das colunas após o commit — isso não mente.
        n_rt = conn.execute(
            "SELECT COUNT(*) FROM articles "
            "WHERE real_title IS NOT NULL AND LENGTH(real_title) > 0").fetchone()[0]
        n_cat = conn.execute(
            "SELECT COUNT(*) FROM articles "
            "WHERE categories IS NOT NULL AND categories LIKE '|%'").fetchone()[0]
        print(f"  {G}linhas alvo (updates)   : {n_target:,}{RST}")
        print(f"  {G}real_title preenchidos  : {n_rt:,}{RST}")
        print(f"  {G}categories preenchidos  : {n_cat:,}{RST}")
    else:
        print(f"{C}{'─' * 66}{RST}")
        print(f"  {D}DRY-RUN: nenhum UPDATE aplicado. Se o termômetro e as{RST}")
        print(f"  {D}amostras estiverem sãos, rode SEM --dry-run para gravar.{RST}")

    print(f"{C}{'═' * 66}{RST}\n")

    # critério de sanidade (só informativo no dry-run; não bloqueia gravação)
    sane = (cov > 80) and (bank_sem_par < n_bank * 0.10)
#    sane = (cov > 80) and (len(bank_sem_par) < n_bank * 0.10)
    if dry_run and not sane:
        print(f"  {R}⚠ casamento parece insano (cobertura {cov:.0f}% ou "
              f"muitos títulos sem par).{RST}")
        print(f"  {R}  NÃO rode o modo real antes de investigar as amostras.{RST}\n")
        return 2
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zim", required=True, help="caminho do ZIM")
    ap.add_argument("--dry-run", action="store_true",
                    help="só extrai + prova o casamento; não grava")
    a = ap.parse_args()
    return harvest(a.zim, dry_run=a.dry_run)


if __name__ == "__main__":
    sys.exit(main())