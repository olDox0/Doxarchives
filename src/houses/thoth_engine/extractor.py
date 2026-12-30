# src/houses/thoth_engine/extractor.py
# -*- coding: utf-8 -*-
"""
ZIMExtractor v3 — Coleta soberana via tabela oficial de clusters.
Não depende do layout dos directory entries (que varia entre specs v5/v6):
  • clusters percorridos pela clusterPtrPos (nada evapora em chunk);
  • blobs extraídos individualmente pela tabela de offsets (nada de lixo
    binário no lead, nada de split('</html>') fantasma);
  • artigos identificados por sniffing de HTML em cada blob;
  • títulos reais colhidos do <title> (não mais Article_N).
Fallback: se a caminhada de clusters não render nada, o scan legado assume.
"""
import os
import re
from html import unescape as _unescape
import zstandard as zstd
from .processor import strip_html_py
from .zim_reader import ZimReader

_TITLE_RE = re.compile(r'<title[^>]*>(.*?)</title>', re.I | re.S)
_TAG_RE = re.compile(r'<[^>]+>')


def _harvest_title(html: str) -> str:
    m = _TITLE_RE.search(html[:20000])
    if not m:
        return ""
    return _unescape(_TAG_RE.sub('', m.group(1))).strip()


def _slug(t: str) -> str:
    t = re.sub(r'[^A-Za-zÀ-ÿ0-9_\- ]+', '', t)
    return t.strip().replace(' ', '_') or "Artigo"


class ZIMExtractor:
    def __init__(self, zim_path: str):
        self.zim_path = zim_path
        self.file_size = os.path.getsize(zim_path)

    # ------------------------------------------------------------------ #
    def yield_articles(self):
        try:
            reader = ZimReader(self.zim_path)
        except Exception as e:
            print(f"⚠️ [EXTRACTOR] header ilegível ({e}); fallback legado.")
            yield from self._legacy_yield()
            return

        seen = set()
        count = 0
        for cidx in range(reader.cluster_count):
            try:
                blobs = reader.cluster_blobs(cidx)
            except Exception:
                continue
            for blob in blobs:
                for html in self._html_docs(blob):
                    count += 1
                    title = _harvest_title(html) or f"Article_{count}"
                    base = f"A/{_slug(title)}"
                    path = base
                    k = 2
                    while path in seen:          # path UNIQUE p/ o Hades
                        path = f"{base}_{k}"
                        k += 1
                    seen.add(path)
                    yield {
                        'id': count,
                        'path': path,
                        'title': title,
                        'html': html,
                        'clean_text': strip_html_py(html),
                        'size': len(html),
                    }
        reader.close()

        if count == 0:
            print("⚠️ [EXTRACTOR] nenhum blob HTML nos clusters; fallback legado.")
            yield from self._legacy_yield()
            return
        print(f"📄 [EXTRACTOR] clusters={reader.cluster_count} "
              f"| artigos HTML reais={count} (verdade do ZIM)")

    # ------------------------------------------------------------------ #
    @staticmethod
    def _html_docs(blob: bytes):
        """Yield 1+ documentos HTML dentro de um blob (apara junk binário)."""
        low = blob.lower()
        pos = low.find(b'<!doctype')
        p2 = low.find(b'<html')
        if p2 >= 0 and (pos < 0 or p2 < pos):
            pos = p2
        if pos < 0:
            return                               # blob binário/CSS/JS: ignora
        html = blob[pos:].decode('utf-8', 'ignore')
        if html.lower().count('<html') <= 1:
            yield html
        else:
            # caso raro: tabela de offsets falhou e o cluster veio inteiro
            for part in html.split('</html>'):
                lowp = part.lower()
                i = lowp.find('<html')
                if i < 0:
                    i = lowp.find('<!doctype')
                if i >= 0 and len(part) - i > 100:
                    yield part[i:] + '</html>'

    # ------------------------------------------------------------------ #
    # Fallback legado (scan de magic number) — só se os clusters falharem. #
    # ------------------------------------------------------------------ #
    def _legacy_yield(self):
        dctx = zstd.ZstdDecompressor()
        with open(self.zim_path, 'rb') as f:
            count = 0
            buffer_size = 1024 * 1024 * 8
            while True:
                abs_pos = f.tell()
                chunk = f.read(buffer_size)
                if not chunk:
                    break
                chunk_pos = 0
                while True:
                    chunk_pos = chunk.find(b'\x28\xb5\x2f\xfd', chunk_pos)
                    if chunk_pos == -1:
                        break
                    try:
                        decomp = dctx.decompress(
                            chunk[chunk_pos:], max_output_size=15 * 1024 * 1024)
                        if b'<' in decomp[:500] or b'A/' in decomp[:10]:
                            html_str = decomp.decode('utf-8', 'ignore')
                            for part in html_str.split('</html>'):
                                if len(part) > 100:
                                    count += 1
                                    clean_html = part + '</html>'
                                    yield {
                                        'id': count,
                                        'path': f"off_{abs_pos + chunk_pos}_{count}",
                                        'title': f"Article_{count}",
                                        'html': clean_html,
                                        'clean_text': strip_html_py(clean_html),
                                        'size': len(clean_html),
                                    }
                    except Exception:
                        pass
                    chunk_pos += 4