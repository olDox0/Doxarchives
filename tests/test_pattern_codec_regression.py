import zstandard as zstd

def test_pattern_codec_round_trip_with_real_pattern_store(
    tmp_path, monkeypatch
):
    from src.houses.thoth_engine import pattern_codec
    from src.houses.thoth_engine.pattern_store import PatternStore

    html_a = (
        "<!doctype html><html><head><title>Alpha</title>"
        "</head><body><main><p>Common wrapper alpha</p>"
        "</main></body></html>"
    )
    html_b = (
        "<!doctype html><html><head><title>Beta</title>"
        "</head><body><main><p>Common wrapper beta</p>"
        "</main></body></html>"
    )

    store_path = tmp_path / "patterns.ptst"

    writer = PatternStore(store_path)
    writer.discover_from_articles(
        [html_a, html_b],
        min_css=10,
        min_line_pct=1.0,
    )
    writer.save()

    # Testa também a leitura do arquivo persistido.
    store = PatternStore(store_path)
    assert store.is_loaded

    monkeypatch.setattr(
        pattern_codec, "get_store", lambda: store
    )

    cctx = zstd.ZstdCompressor(level=3)
    dctx = zstd.ZstdDecompressor()

    blob = pattern_codec.compress(html_a, cctx)

    assert blob.startswith(pattern_codec.FLAG_PATTERN)
    assert pattern_codec.decompress(blob, dctx) == html_a