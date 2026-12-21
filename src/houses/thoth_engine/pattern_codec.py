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

_STORE_UNSET = object()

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

def compress(html, cctx, store=_STORE_UNSET):
    """
    Codifica HTML com PatternStore e comprime com Zstandard.

    store explícito: usa o contexto fornecido.
    store omitido: mantém compatibilidade com o singleton legado.
    """
    if store is _STORE_UNSET:
        store = get_store()

    if store is not None and store.is_loaded:
        encoded = store.encode(html)
        return FLAG_PATTERN + cctx.compress(encoded)

    return FLAG_LEGACY + cctx.compress(html.encode("utf-8"))


def decompress_bytes(blob, dctx, store=_STORE_UNSET):
    """Return original UTF-8 bytes, preserving raw Zstd output for integrity checks."""
    if not blob:
        return b""
    if blob[:4] == ZSTD_MAGIC:
        return dctx.decompress(blob)
    flag, payload = blob[0:1], blob[1:]
    if flag == FLAG_PATTERN:
        active_store = get_store() if store is _STORE_UNSET else store
        if active_store is None or not active_store.is_loaded:
            raise RuntimeError("PatternStore não encontrado para blob codificado por padrões.")
        return active_store.decode(dctx.decompress(payload)).encode("utf-8")
    # Preserve legacy behavior for non-pattern flags.
    return dctx.decompress(payload)


def decompress(blob, dctx, store=_STORE_UNSET):
    """Decode raw Zstd or Pattern Codec content to text."""
    return decompress_bytes(blob, dctx, store).decode("utf-8", errors="ignore")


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