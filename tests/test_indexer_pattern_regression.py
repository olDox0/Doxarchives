import zstandard as zstd

from src.houses.thoth_engine.pattern_codec import FLAG_PATTERN
from src.houses.thoth_engine.pattern_store import PatternStore
from src.houses.thoth_engine.hades_indexer_v8 import HadesIndexerV8


def test_indexer_compresses_html_with_its_loaded_pattern_store(tmp_path):
    html_a = (
        "<!doctype html><html><head><title>Alpha</title></head>"
        "<body><main><p>Common structure alpha</p></main></body></html>"
    )
    html_b = (
        "<!doctype html><html><head><title>Beta</title></head>"
        "<body><main><p>Common structure beta</p></main></body></html>"
    )

    pattern_path = tmp_path / "thoth_patterns.ptst"

    writer = PatternStore(pattern_path)
    writer.discover_from_articles(
        [html_a, html_b],
        min_css=10,
        min_line_pct=1.0,
    )
    writer.save()

    db_path = tmp_path / "indexer_test.db"
    indexer = HadesIndexerV8(
        str(db_path),
        batch_size=100,
    )

    indexer.load_pattern_store()

    assert indexer.use_patterns
    assert indexer.pattern_store.is_loaded

    indexer.add_article(
        "test/article_1",
        "Alpha",
        "Texto limpo para FTS",
        html_content=html_a,
    )

    stored = indexer._current_batch[-1]
    blob = stored[2]

    assert blob.startswith(FLAG_PATTERN)

    encoded = zstd.ZstdDecompressor().decompress(blob[1:])
    recovered = indexer.pattern_store.decode(encoded)

    assert recovered == html_a
    assert stored[3] == "Texto limpo para FTS"
    assert stored[4] == len(html_a.encode("utf-8"))