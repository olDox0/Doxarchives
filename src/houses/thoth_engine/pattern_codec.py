# src/houses/thoth_engine/pattern_codec.py
"""
Pattern Codec — Central integration point for PatternStore compression.
All encode/decode of article content MUST go through this module.
This guarantees backward compatibility with legacy blobs.

WRITE path:
    blob = pattern_codec.compress(html, cctx)

READ path:
    html = pattern_codec.decompress(blob, dctx)
"""
import os
from pathlib import Path

_store = None
_store_loaded = False

FLAG_LEGACY  = b"\x00"
FLAG_PATTERN = b"\x01"
ZSTD_MAGIC   = b"\x28\xb5\x2f\xfd"  # Magic Number do frame Zstd puro (0xFD2FB528)

_DEFAULT_STORE_PATH = Path("data/thoth_patterns.ptst")

def get_store():
    """
    Get or initialize the global PatternStore singleton.
    Returns None if no pattern file exists (graceful fallback).
    """
    global _store, _store_loaded
    if _store_loaded:
        return _store
    _store_loaded = True
    
    env_path = os.environ.get("THOTH_PATTERN_STORE")
    store_path = Path(env_path) if env_path else _DEFAULT_STORE_PATH
    
    if store_path.exists():
        from src.houses.thoth_engine.pattern_store import PatternStore
        _store = PatternStore(store_path)
        return _store
    return None

def compress(html, cctx):
    """
    Compress an article HTML for storage.
    
    Pipeline:
    1. If PatternStore is loaded: encode HTML with patterns
    2. Compress with Zstd (using provided compressor context)
    3. Prepend flag byte (0x00 = legacy, 0x01 = pattern)
    
    Args:
        html: original HTML string
        cctx: zstd.ZstdCompressor instance (with or without dict)
    
    Returns:
        bytes: FLAG_BYTE + zstd_compressed_data
    """
    store = get_store()
    
    if store and store.is_loaded:
        encoded = store.encode(html)
        return FLAG_PATTERN + cctx.compress(encoded)
    else:
        return FLAG_LEGACY + cctx.compress(html.encode("utf-8"))

def decompress(blob, dctx):
    """
    Decompress an article blob back to HTML.
    Auto-detects format based on Zstd Magic Number or Pattern Flags.
    
    Args:
        blob: bytes from SQLite (compressed_content column)
        dctx: zstd.ZstdDecompressor instance (with or without dict)
    
    Returns:
        str: original HTML
    """
    if not blob:
        return ""
    
    # 1. DETECÇÃO SOBERANA: É um frame Zstd puro (HadesIndexerV8)?
    # O HadesIndexerV8 grava o blob diretamente, sem byte de flag.
    # O frame Zstd sempre começa com o Magic Number 0xFD2FB528.
    if blob[:4] == ZSTD_MAGIC:
        return dctx.decompress(blob).decode("utf-8", errors="ignore")
    
    # 2. Fallback: Verifica flags do Pattern Codec
    flag = blob[0:1]
    payload = blob[1:]
    
    if flag == FLAG_PATTERN:
        store = get_store()
        if store and store.is_loaded:
            encoded = dctx.decompress(payload)
            return store.decode(encoded)
        else:
            raise RuntimeError(
                "PatternStore not found but blob uses pattern encoding. "
                "Ensure data/thoth_patterns.ptst exists."
            )
    
    # 3. Fallback para FLAG_LEGACY ou blobs antigos
    return dctx.decompress(payload).decode("utf-8", errors="ignore")

def is_pattern_encoded(blob):
    """Check if a blob uses pattern encoding."""
    return bool(blob) and blob[0:1] == FLAG_PATTERN

def stats():
    """Return pattern codec status."""
    store = get_store()
    if store:
        return {
            "active": True,
            "store_path": str(store.path),
            **store.stats(),
        }
    return {"active": False, "store_path": None}