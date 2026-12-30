# investigate_integrity.py
# -*- coding: utf-8 -*-
"""Censo oficial do ZIM (diretório) vs auditoria do Hades (banco)."""
import sqlite3, struct
from pathlib import Path
import zstandard as zstd

ZIM_PATH  = Path("data/zim/wikipedia_pt_computer_maxi_2026-01.zim")
DB_PATH   = Path("data/thoth_zstd_v8.db")
DICT_PATH = Path("data/thoth_dictionary.zdict")

def zim_census(path: Path):
    with open(path, "rb") as f:
        head = f.read(80)
    (magic,) = struct.unpack_from("<I", head, 0)
    major, minor = struct.unpack_from("<HH", head, 4)
    article_count, cluster_count = struct.unpack_from("<II", head, 24)
    url_ptr, _title_idx, cluster_ptr, mime_pos = struct.unpack_from("<QQQQ", head, 32)
    print(f"[ZIM] magic=0x{magic:08X} (esperado 0x044D495A) v{major}.{minor}")
    print(f"[ZIM] entradas no header : {article_count}")
    print(f"[ZIM] clusters           : {cluster_count}")
    if magic != 0x044D495A:
        print("[ZIM] ⚠️ magic inválido — censo abortado.")
        return None

    with open(path, "rb") as f:
        # 1. Lista MIME
        mimes = []
        f.seek(mime_pos)
        while True:
            s = b""
            while True:
                c = f.read(1)
                if c in (b"", b"\x00"): break
                s += c
            if not s: break
            mimes.append(s)

        # 2. Diretório completo (ponteiros de URL)
        f.seek(url_ptr)
        ptrs = struct.unpack(f"<{article_count}Q", f.read(8 * article_count))

        ns_count, html_articles, redirects = {}, 0, 0
        for p in ptrs:
            f.seek(p)
            meta = f.read(15)                      # mime(2) ns(1) rev(4) cluster(4) blob(4)
            (mt,) = struct.unpack_from("<H", meta, 0)
            ns = meta[2:3]
            if mt == 0xFFFF:
                redirects += 1
                continue
            rest = meta[15:]
            url = rest.split(b"\x00")[0] if b"\x00" in rest else rest
            # url pode começar após os 15 bytes; garante leitura completa:
            if not url:
                f.seek(p + 15)
                url = b""
                while True:
                    c = f.read(1)
                    if c in (b"", b"\x00"): break
                    url += c
            key = ns.decode("latin1")
            ns_count[key] = ns_count.get(key, 0) + 1
            if mt < len(mimes) and mimes[mt].startswith(b"text/html"):
                if ns in (b"A", b"C") or url[:2] in (b"A/", b"C/"):
                    html_articles += 1

    print(f"[ZIM] redirects          : {redirects}")
    print(f"[ZIM] namespaces         : {ns_count}")
    print(f"[ZIM] ✅ ARTIGOS HTML REAIS (A/C): {html_articles}")
    return html_articles

def audit_db():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("SELECT id, title, compressed_content FROM articles").fetchall()
    dict_data = zstd.ZstdCompressionDict(DICT_PATH.read_bytes()) if DICT_PATH.exists() else None
    dctx = zstd.ZstdDecompressor(dict_data=dict_data) if dict_data else zstd.ZstdDecompressor()

    corrupted, ok = [], 0
    for aid, title, blob in rows:
        try:
            text = dctx.decompress(blob).decode("utf-8", "ignore")
        except Exception as e:
            corrupted.append((aid, f"undecompressable: {e}", ""))
            continue
        head = text[:300]
        bad = sum(1 for ch in head if ord(ch) < 32 and ch not in "\n\t\r")
        if bad > 3 or "\x00" in text[:1000]:
            corrupted.append((aid, f"{bad} bytes de controle no lead", text[:48]))
        else:
            ok += 1
    conn.close()

    print(f"\n[DB ] total no banco     : {len(rows)}")
    print(f"[DB ] íntegros           : {ok}")
    print(f"[DB ] ⚠️ corrompidos     : {len(corrupted)}")
    for aid, reason, preview in corrupted[:10]:
        print(f"      • id={aid:<6} {reason}")
        if preview:
            print(f"        lead: {preview!r}")
    return len(rows), ok, len(corrupted)

if __name__ == "__main__":
    print("=" * 66)
    print("🔬 CENSO ZIM (verdade oficial) vs HADES (o que sobreviveu)")
    print("=" * 66)
    real = zim_census(ZIM_PATH)
    total, ok, bad = audit_db()
    print("\n" + "=" * 66)
    if real:
        print(f"📊 VEREDITO: ZIM tem {real} artigos reais; banco tem {total} "
              f"({ok} íntegros, {bad} corrompidos).")
        print(f"   Δ evaporados/desviados ≈ {real - ok}")
    print("=" * 66)