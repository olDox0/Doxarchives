# src/houses/thoth_engine/pattern_store.py
"""
PatternStore — Persistent Pattern Macro Compression for Thotharchive
====================================================================

3-phase pipeline that removes structural redundancy from Wikipedia HTML
before Zstd compression, yielding ~20% additional savings.

Phases:
  1. Template:  Common prefix/post-title/suffix regions (~1.2 KB/article)
  2. CSS:       Repeated <style> blocks (infobox, navbox, etc.)
  3. Lines:     Multi-line HTML boilerplate (head links, body wrappers)

Discovery runs once (~70s) and is cached to a .ptst file.
Encode/decode operate per-article and are fast.

File format: .ptst (Pattern Store, version 2)

Usage:
    store = PatternStore("data/thoth_patterns.ptst")

    # Initial setup (one-time)
    store.discover_from_articles(articles)
    store.save()

    # Production hot path
    encoded_bytes = store.encode(html)       # bytes, ready for zstd
    original_html = store.decode(encoded_bytes)  # str, original HTML
"""
import re
import time
import hashlib
import struct
from collections import Counter, defaultdict
from pathlib import Path

# ============================================================
#  MAGIC & VERSION
# ============================================================

_STORE_MAGIC = b"PTST"
_STORE_VERSION = 2
_ART_VERSION = 0x02

# ============================================================
#  MARKERS (embedded in the encoded "middle" content)
# ============================================================

# CSS pattern marker: <!-- PMX:N -->
_PM_FMT = "<!-- PMX:{pid} -->"
_PM_RE = re.compile(r"<!-- PMX:(\d+) -->")

# Multi-line block marker: «LB:XX:w1,w2,...»
_BL_RE = re.compile(r"«LB:([0-9a-f]{2}):([\d,]+)»")

# Single-byte delimiters for template regions (not valid in normal HTML)
_D_TITLE = b"\x01"   # separates pre_junk from title
_D_MID   = b"\x02"   # separates title from middle
_D_END   = b"\x03"   # separates middle from post_junk

# ============================================================
#  HELPERS
# ============================================================

_STYLE_RE = re.compile(r"<style[^>]*>(.*?)</style>", re.DOTALL)


def _lcp(strs):
    """Longest common prefix (char-by-char)."""
    if not strs:
        return ""
    p = strs[0]
    for s in strs[1:]:
        ml = min(len(p), len(s))
        i = 0
        while i < ml and p[i] == s[i]:
            i += 1
        p = p[:i]
        if not p:
            break
    return p


def _lcs(strs):
    """Longest common suffix (char-by-char)."""
    if not strs:
        return ""
    s0 = strs[0]
    for s in strs[1:]:
        ml = min(len(s0), len(s))
        i = 1
        while i <= ml and s0[-i] == s[-i]:
            i += 1
        s0 = s0[-(i - 1):] if i > 1 else ""
        if not s0:
            break
    return s0


def _align(html):
    """Align to <html>...</html>. Returns (pre_junk, aligned, post_junk)."""
    start = html.find("<html")
    if start < 0:
        start = html.find("<!DOCTYPE")
    if start < 0:
        start = 0
    end = html.rfind("</html>")
    if end >= 0:
        end += len("</html>")
    else:
        end = len(html)
    return html[:start], html[start:end], html[end:]


# ============================================================
#  PATTERN STORE
# ============================================================

class PatternStore:
    """
    Persistent store for HTML pattern tables.

    Lifecycle:
        1. Create: store = PatternStore("data/patterns.ptst")
        2. Discover: store.discover_from_articles(articles)
        3. Save: store.save()
        4. Use: encoded = store.encode(html)
                html = store.decode(encoded)
    """

    def __init__(self, path=None):
        self.path = Path(path) if path else None

        # Pattern tables (populated by discover or load)
        self.template = None       # {"region_a", "region_b", "region_c"}
        self.css_patterns = {}     # {pid: {"full_block", "inner_norm", ...}}
        self.line_patterns = []    # [{"stripped_lines", "article_count", ...}]

        # Internal caches for fast encode/decode
        self._css_norms = {}       # {pid: inner_normalized}
        self._line_index = defaultdict(list)  # {first_line: [(pid, lines), ...]}

        self._loaded = False
        self._created_at = None
        self._article_count = 0

        # Auto-load if file exists
        if self.path and self.path.exists():
            self.load()

    # ----------------------------------------------------------
    #  Properties
    # ----------------------------------------------------------

    @property
    def is_loaded(self):
        return self._loaded

    @property
    def has_template(self):
        return self.template is not None

    @property
    def css_count(self):
        return len(self.css_patterns)

    @property
    def line_count(self):
        return len(self.line_patterns)

    # ----------------------------------------------------------
    #  Discovery (one-time, ~70s for 500 articles)
    # ----------------------------------------------------------

    def discover_from_articles(self, articles, min_css=10,
                               min_line_pct=0.90, verbose=False):
        """
        Discover all pattern types from a batch of articles.

        Args:
            articles: list of dicts with "html" key, or list of HTML strings
            min_css: minimum article count for CSS patterns
            min_line_pct: minimum % of articles for line patterns (0.0-1.0)
            verbose: print progress
        """
        # Normalize input
        if articles and isinstance(articles[0], dict):
            htmls = [a["html"] for a in articles]
        else:
            htmls = list(articles)

        self._article_count = len(htmls)

        if verbose:
            print(f"   PatternStore: descobrindo padroes em {len(htmls)} artigos...")

        # Phase 1: Template
        t0 = time.perf_counter()
        aligned_pairs = [_align(h) for h in htmls]
        aligned_texts = [p[1] for p in aligned_pairs]
        self._discover_template(aligned_texts)
        if verbose:
            dt = time.perf_counter() - t0
            tb = sum(len(self.template[k].encode("utf-8"))
                     for k in ("region_a", "region_b", "region_c"))
            print(f"   Template: {tb} bytes em {dt:.1f}s")

        # Phase 2: CSS
        t0 = time.perf_counter()
        self._discover_css(htmls, min_css)
        if verbose:
            dt = time.perf_counter() - t0
            print(f"   CSS: {len(self.css_patterns)} padroes em {dt:.1f}s")

        # Phase 3: Multi-line
        t0 = time.perf_counter()
        self._discover_lines(aligned_texts, min_line_pct)
        if verbose:
            dt = time.perf_counter() - t0
            print(f"   Multi-line: {len(self.line_patterns)} padroes em {dt:.1f}s")

        self._build_caches()
        self._loaded = True
        self._created_at = int(time.time())

    # ----------------------------------------------------------
    #  Encode / Decode (hot path, ~1-10ms per article)
    # ----------------------------------------------------------

    def encode(self, html):
        """
        Encode HTML using all discovered patterns.

        Returns:
            bytes: compact representation ready for zstd compression.
                   Use decode() to recover the original HTML.
        """
        pre, aligned, post = _align(html)

        # Template extraction — só para páginas que realmente seguem o modelo.
        # Sem essa conferência, uma página de outro site perdia o começo e
        # ganhava o cabeçalho e o rodapé do site usado para criar o modelo.
        use_template = self.has_template and self._matches_template(aligned)
        if use_template:
            title, middle = self._extract_middle(aligned)
            has_close = True
        else:
            title = ""
            middle = aligned
            has_close = False

        # CSS encoding
        if self.css_patterns:
            middle = self._css_encode(middle)

        # Line encoding
        if self.line_patterns:
            middle = self._line_encode(middle)

        # Serialize to compact bytes
        flags = (1 if has_close else 0) | (2 if use_template else 0)

        parts = [
            struct.pack("<BB", _ART_VERSION, flags),
        ]
        for val in [pre, title, middle, post]:
            raw = val.encode("utf-8")
            parts.append(struct.pack("<I", len(raw)))
            parts.append(raw)

        return b"".join(parts)

    def decode(self, data):
        """
        Decode pattern-encoded bytes back to original HTML.

        Args:
            data: bytes from encode()

        Returns:
            str: original HTML
        """
        offset = 0
        version = data[offset]
        offset += 1
        flags = data[offset]
        offset += 1

        has_close = bool(flags & 1)
        has_template = bool(flags & 2)

        # Read 4 fields
        fields = []
        for _ in range(4):
            length = struct.unpack_from("<I", data, offset)[0]
            offset += 4
            fields.append(data[offset:offset + length].decode("utf-8"))
            offset += length

        pre, title, middle, post = fields

        # Reverse line patterns
        if self.line_patterns:
            middle = self._line_decode(middle)

        # Reverse CSS patterns
        if self.css_patterns:
            middle = self._css_decode(middle)

        # Reconstruct template
        if has_template and self.has_template:
            result = self.template["region_a"] + title
            if has_close:
                result += "</title>"
            result += self.template["region_b"] + middle + self.template["region_c"]
        else:
            result = middle

        return pre + result + post

    # ----------------------------------------------------------
    #  Persistence
    # ----------------------------------------------------------

    def save(self, path=None):
        """Save pattern tables to .ptst file."""
        p = Path(path) if path else self.path
        if not p:
            raise ValueError("No path specified")

        p.parent.mkdir(parents=True, exist_ok=True)

        with open(p, "wb") as f:
            f.write(self._serialize())

        if hasattr(self, 'path') and not path:
            self.path = p

    def load(self, path=None):
        """Load pattern tables from .ptst file."""
        p = Path(path) if path else self.path
        if not p or not p.exists():
            raise FileNotFoundError(f"Pattern file not found: {p}")

        with open(p, "rb") as f:
            data = f.read()

        self._deserialize(data)
        self._build_caches()
        self._loaded = True

    # ----------------------------------------------------------
    #  Stats
    # ----------------------------------------------------------

    def stats(self):
        """Return pattern statistics as a dict."""
        tmpl_bytes = 0
        if self.has_template:
            tmpl_bytes = sum(
                len(self.template[k].encode("utf-8"))
                for k in ("region_a", "region_b", "region_c")
            )

        css_bytes = sum(
            len(p["full_block"].encode("utf-8")) * p.get("article_count", 0)
            for p in self.css_patterns.values()
        )

        line_bytes = sum(
            sum(len(l.encode("utf-8")) for l in p["stripped_lines"]) * p.get("article_count", 0)
            for p in self.line_patterns
        )

        return {
            "loaded": self._loaded,
            "article_count": self._article_count,
            "created_at": self._created_at,
            "template_bytes": tmpl_bytes,
            "template_regions": {
                "a": len(self.template["region_a"].encode("utf-8")) if self.has_template else 0,
                "b": len(self.template["region_b"].encode("utf-8")) if self.has_template else 0,
                "c": len(self.template["region_c"].encode("utf-8")) if self.has_template else 0,
            },
            "css_patterns": len(self.css_patterns),
            "css_redundant_bytes": css_bytes,
            "line_patterns": len(self.line_patterns),
            "line_redundant_bytes": line_bytes,
            "file_path": str(self.path) if self.path else None,
        }

    # ===========================================================
    #  INTERNAL: Template Discovery
    # ===========================================================

    def _discover_template(self, aligned_texts):
        region_a = _lcp(aligned_texts)

        rest_after_title = []
        for txt in aligned_texts:
            close_pos = txt.find("</title>", len(region_a))
            if close_pos >= 0:
                rest_after_title.append(txt[close_pos + len("</title>"):])
            else:
                rest_after_title.append(txt[len(region_a):])

        region_b = _lcp(rest_after_title)
        region_c = _lcs(rest_after_title)

        if rest_after_title:
            min_rest = min(len(r) for r in rest_after_title)
            overlap = len(region_b) + len(region_c) - min_rest
            if overlap > 0:
                region_c = region_c[overlap:]

        self.template = {
            "region_a": region_a,
            "region_b": region_b,
            "region_c": region_c,
        }

    def _matches_template(self, aligned):
        ra, rb, rc = (self.template[k] for k in ("region_a", "region_b", "region_c"))
        if not aligned.startswith(ra):
            return False
        close_pos = aligned.find("</title>", len(ra))
        if close_pos < 0:
            return False
        rest = aligned[close_pos + len("</title>"):]
        return len(rest) >= len(rb) + len(rc) and rest.startswith(rb) and rest.endswith(rc)

    def _extract_middle(self, aligned):
        ra = self.template["region_a"]
        rb = self.template["region_b"]
        rc = self.template["region_c"]

        close_pos = aligned.find("</title>", len(ra))
        if close_pos >= 0:
            title = aligned[len(ra):close_pos]
            rest = aligned[close_pos + len("</title>"):]
        else:
            title = aligned[len(ra):]
            rest = ""

        after_b = rest[len(rb):] if rest.startswith(rb) else rest
        middle = after_b[:-len(rc)] if rc and after_b.endswith(rc) else after_b

        return title, middle

    # ===========================================================
    #  INTERNAL: CSS Pattern Discovery & Encode/Decode
    # ===========================================================

    def _discover_css(self, htmls, min_articles):
        hash_to_info = {}
        for i, html in enumerate(htmls):
            seen = set()
            for m in _STYLE_RE.finditer(html):
                full = m.group(0)
                inner = m.group(1)
                if len(inner.strip()) <= 50:
                    continue
                inner_norm = re.sub(r"\s+", " ", inner).strip()
                h = hashlib.sha256(inner_norm.encode("utf-8")).hexdigest()[:16]
                if h in seen:
                    continue
                seen.add(h)
                if h not in hash_to_info:
                    hash_to_info[h] = {
                        "full_block": full,
                        "inner_norm": inner_norm,
                        "articles": set(),
                        "bytes_per_article": len(full.encode("utf-8")),
                    }
                hash_to_info[h]["articles"].add(i)

        pid = 0
        for h, info in hash_to_info.items():
            count = len(info["articles"])
            if count >= min_articles:
                self.css_patterns[pid] = {
                    "full_block": info["full_block"],
                    "inner_norm": info["inner_norm"],
                    "article_count": count,
                    "bytes_per_article": info["bytes_per_article"],
                }
                pid += 1

    def _css_encode(self, text):
        result = text
        for pid, info in self.css_patterns.items():
            target = info["inner_norm"]
            marker = _PM_FMT.format(pid=pid)

            def _make_replacer(tn, mk):
                def replacer(m):
                    if re.sub(r"\s+", " ", m.group(1).strip()).strip() == tn:
                        return mk
                    return m.group(0)
                return replacer

            result = _STYLE_RE.sub(_make_replacer(target, marker), result)
        return result

    def _css_decode(self, text):
        def expand(m):
            pid = int(m.group(1))
            if pid in self._css_norms:
                return self._css_norms[pid]
            return m.group(0)
        return _PM_RE.sub(expand, text)

    # ===========================================================
    #  INTERNAL: Multi-Line Discovery & Encode/Decode
    # ===========================================================

    def _discover_lines(self, aligned_texts, min_pct):
        n = len(aligned_texts)
        min_count = int(n * min_pct)

        article_lines = []
        for txt in aligned_texts:
            lines = txt.splitlines(keepends=True)
            pairs = [(line, line.strip()) for line in lines]
            article_lines.append(pairs)

        covered = [set() for _ in range(n)]
        found = []

        for win_size in range(8, 1, -1):
            window_counter = Counter()
            window_articles = defaultdict(set)

            for art_idx, pairs in enumerate(article_lines):
                seen = set()
                for i in range(len(pairs) - win_size + 1):
                    if any((art_idx, i + k) in covered[art_idx]
                           for k in range(win_size)):
                        continue

                    key = tuple(pairs[i + k][1] for k in range(win_size))
                    if any(len(s) < 5 for s in key):
                        continue
                    if key in seen:
                        continue
                    seen.add(key)

                    window_counter[key] += 1
                    window_articles[key].add(art_idx)

            for key, count in window_counter.items():
                if count < min_count:
                    continue

                total_bytes = sum(
                    len(s.encode("utf-8")) for s in key
                ) * count

                found.append({
                    "stripped_lines": list(key),
                    "article_count": count,
                    "article_set": window_articles[key],
                    "total_bytes": total_bytes,
                })

                for art_idx in window_articles[key]:
                    pairs = article_lines[art_idx]
                    for i in range(len(pairs) - win_size + 1):
                        test = tuple(pairs[i + k][1] for k in range(win_size))
                        if test == key:
                            for k in range(win_size):
                                covered[art_idx].add(i + k)

        found.sort(key=lambda p: p["total_bytes"], reverse=True)
        self.line_patterns = found[:256]  # max 256 patterns (1-byte hex index)

    def _line_encode(self, text):
        lines = text.splitlines(keepends=True)
        n_lines = len(lines)
        replaced = [False] * n_lines
        replacements = {}

        for pid, pat in enumerate(self.line_patterns):
            stripped_lines = pat["stripped_lines"]
            win = len(stripped_lines)

            # Use index for fast lookup
            first = stripped_lines[0]
            candidates = self._line_index.get(first, [])
            if not candidates:
                continue

            i = 0
            while i <= n_lines - win:
                if any(replaced[i + k] for k in range(win)):
                    i += 1
                    continue

                match = all(
                    lines[i + k].strip() == stripped_lines[k]
                    for k in range(win)
                )

                if match:
                    indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
                    iwidths = ",".join(
                        str(len(lines[i + k]) - len(lines[i + k].lstrip()))
                        for k in range(win)
                    )
                    tok = f"«LB:{pid:02x}:{iwidths}»"
                    replacements[i] = (indent + tok + "\n", win)
                    for k in range(win):
                        replaced[i + k] = True
                    i += win
                else:
                    i += 1

        result = []
        i = 0
        while i < n_lines:
            if i in replacements:
                token_line, skip = replacements[i]
                result.append(token_line)
                i += skip
            else:
                result.append(lines[i])
                i += 1

        return "".join(result)

    def _line_decode(self, text):
        lines = text.splitlines(keepends=True)
        result = []

        for line in lines:
            stripped = line.strip()
            m = _BL_RE.match(stripped)
            if m:
                pid = int(m.group(1), 16)
                iwidths = [int(x) for x in m.group(2).split(",")]
                if pid < len(self.line_patterns):
                    s_lines = self.line_patterns[pid]["stripped_lines"]
                    for sl, iw in zip(s_lines, iwidths):
                        result.append(" " * iw + sl + "\n")
                else:
                    result.append(line)
            else:
                result.append(line)

        return "".join(result)

    # ===========================================================
    #  INTERNAL: Cache Building
    # ===========================================================

    def _build_caches(self):
        # CSS decode cache: pid -> full_block
        self._css_norms = {
            pid: info["full_block"]
            for pid, info in self.css_patterns.items()
        }

        # Line encode index: first_stripped_line -> [(pid, stripped_lines), ...]
        self._line_index.clear()
        for pid, pat in enumerate(self.line_patterns):
            if pat["stripped_lines"]:
                first = pat["stripped_lines"][0]
                self._line_index[first].append((pid, pat["stripped_lines"]))

    # ===========================================================
    #  INTERNAL: Serialization (.ptst file format)
    # ===========================================================

    def _serialize(self):
        parts = []

        # Header
        parts.append(_STORE_MAGIC)
        parts.append(struct.pack("<BQ", _STORE_VERSION, int(time.time())))
        parts.append(struct.pack("<I", self._article_count))

        # Template section
        has_tmpl = self.has_template
        parts.append(struct.pack("<B", 1 if has_tmpl else 0))
        if has_tmpl:
            for key in ("region_a", "region_b", "region_c"):
                raw = self.template[key].encode("utf-8")
                parts.append(struct.pack("<I", len(raw)))
                parts.append(raw)

        # CSS section
        parts.append(struct.pack("<H", len(self.css_patterns)))
        for pid, info in sorted(self.css_patterns.items()):
            block = info["full_block"].encode("utf-8")
            parts.append(struct.pack("<H", pid))
            parts.append(struct.pack("<I", len(block)))
            parts.append(block)

        # Line section
        parts.append(struct.pack("<H", len(self.line_patterns)))
        for pid, pat in enumerate(self.line_patterns):
            content = "\n".join(pat["stripped_lines"]).encode("utf-8")
            parts.append(struct.pack("<H", pid))
            parts.append(struct.pack("<H", len(pat["stripped_lines"])))
            parts.append(struct.pack("<I", len(content)))
            parts.append(content)

        return b"".join(parts)

    def _deserialize(self, data):
        offset = 0

        # Header
        magic = data[offset:offset + 4]
        offset += 4
        if magic != _STORE_MAGIC:
            raise ValueError(f"Invalid .ptst magic: {magic!r}")

        version = data[offset]
        offset += 1
        if version > _STORE_VERSION:
            raise ValueError(f"Unsupported .ptst version: {version}")

        self._created_at = struct.unpack_from("<Q", data, offset)[0]
        offset += 8
        self._article_count = struct.unpack_from("<I", data, offset)[0]
        offset += 4

        # Template
        has_tmpl = data[offset]
        offset += 1
        self.template = None
        if has_tmpl:
            regions = {}
            for key in ("region_a", "region_b", "region_c"):
                length = struct.unpack_from("<I", data, offset)[0]
                offset += 4
                regions[key] = data[offset:offset + length].decode("utf-8")
                offset += length
            self.template = regions

        # CSS
        css_count = struct.unpack_from("<H", data, offset)[0]
        offset += 2
        self.css_patterns = {}
        for _ in range(css_count):
            pid = struct.unpack_from("<H", data, offset)[0]
            offset += 2
            blen = struct.unpack_from("<I", data, offset)[0]
            offset += 4
            block = data[offset:offset + blen].decode("utf-8")
            offset += blen
            inner_m = _STYLE_RE.search(block)
            inner_norm = re.sub(r"\s+", " ", inner_m.group(1)).strip() if inner_m else ""
            self.css_patterns[pid] = {
                "full_block": block,
                "inner_norm": inner_norm,
                "article_count": 0,
                "bytes_per_article": len(block.encode("utf-8")),
            }

        # Lines
        line_count = struct.unpack_from("<H", data, offset)[0]
        offset += 2
        self.line_patterns = []
        for _ in range(line_count):
            pid = struct.unpack_from("<H", data, offset)[0]
            offset += 2
            n_lines = struct.unpack_from("<H", data, offset)[0]
            offset += 2
            clen = struct.unpack_from("<I", data, offset)[0]
            offset += 4
            content = data[offset:offset + clen].decode("utf-8")
            offset += clen
            stripped = content.split("\n")
            self.line_patterns.append({
                "stripped_lines": stripped,
                "article_count": 0,
                "total_bytes": 0,
            })


# ============================================================
#  INTEGRATION HELPERS
# ============================================================

# Prefix byte for compressed_content blobs
#   0x00 = legacy zstd (no patterns)
#   0x01 = pattern-encoded + zstd
FLAG_LEGACY  = b"\x00"
FLAG_PATTERN = b"\x01"


def compress_article(html, zstd_compressor, pattern_store=None):
    """
    Compress an article for storage.

    Args:
        html: original HTML string
        zstd_compressor: zstd.ZstdCompressor instance
        pattern_store: PatternStore instance (optional)

    Returns:
        bytes: prefixed compressed blob (FLAG + zstd_data)
    """
    if pattern_store and pattern_store.is_loaded:
        encoded = pattern_store.encode(html)
        return FLAG_PATTERN + zstd_compressor.compress(encoded)
    else:
        return FLAG_LEGACY + zstd_compressor.compress(html.encode("utf-8"))


def decompress_article(blob, zstd_decompressor, pattern_store=None):
    """
    Decompress an article from storage.

    Args:
        blob: prefixed compressed bytes (from compress_article)
        zstd_decompressor: zstd.ZstdDecompressor instance
        pattern_store: PatternStore instance (optional, needed for 0x01)

    Returns:
        str: original HTML
    """
    if not blob:
        return ""

    flag = blob[0:1]
    payload = blob[1:]

    if flag == FLAG_PATTERN and pattern_store:
        encoded = zstd_decompressor.decompress(payload)
        return pattern_store.decode(encoded)
    else:
        # Legacy: raw zstd
        return zstd_decompressor.decompress(payload).decode("utf-8")