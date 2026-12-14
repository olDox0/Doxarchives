import zstandard as zstd
def test_handlers_use_real_pattern_codec(tmp_path, monkeypatch):
    import sys
    import types

    from src.houses.thoth_engine import pattern_codec
    from src.houses.thoth_engine import searcher as searcher_module

    monkeypatch.setattr(pattern_codec, "_store", None)
    monkeypatch.setattr(pattern_codec, "_store_loaded", True)

    ganesha = types.ModuleType(
        "src.houses.benzaiten_gui.ganesha_index"
    )

    class DummySuggestionIndex:
        def __init__(self, db_path):
            pass

        def warmup(self):
            pass

    ganesha.SuggestionIndex = DummySuggestionIndex
    monkeypatch.setitem(
        sys.modules,
        "src.houses.benzaiten_gui.ganesha_index",
        ganesha,
    )

    opened = []
    RealSearcher = searcher_module.NexusSearcher

    class TrackingSearcher(RealSearcher):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            opened.append(self)

    monkeypatch.setattr(
        searcher_module, "NexusSearcher", TrackingSearcher
    )

    from src.houses.benzaiten_gui.handlers import make_handlers

    db_path = tmp_path / "integration.db"
    db_path.touch()

    handlers = make_handlers(str(db_path))
    expected = "Teste real de descompressão Zstandard: português."

    compressed = zstd.ZstdCompressor(level=3).compress(
        expected.encode("utf-8")
    )

    try:
        legacy_blob = pattern_codec.FLAG_LEGACY + compressed

        assert handlers["_decompress"](legacy_blob) == expected
        assert handlers["_decompress"](compressed) == expected
    finally:
        for instance in opened:
            instance.close()


def test_cli_index_refuses_existing_database(tmp_path, monkeypatch):
    import sys
    import types

    from click.testing import CliRunner

    pipeline_module = types.ModuleType(
        "src.houses.thoth_engine.strap_pipeline"
    )

    calls = []

    class ForbiddenPipeline:
        def __init__(self, *args, **kwargs):
            calls.append((args, kwargs))
            raise AssertionError("Pipeline não deveria ser iniciado")

    pipeline_module.StrapPipeline = ForbiddenPipeline

    monkeypatch.setitem(
        sys.modules,
        "src.houses.thoth_engine.strap_pipeline",
        pipeline_module,
    )

    import thoth_cli

    zim_path = tmp_path / "source.zim"
    zim_path.write_bytes(b"temporary ZIM placeholder")

    db_path = tmp_path / "existing.db"
    original = b"DATABASE CONTENT THAT MUST BE PRESERVED"
    db_path.write_bytes(original)

    result = CliRunner().invoke(
        thoth_cli.cli,
        ["index", str(zim_path), "--db", str(db_path)],
    )

    assert result.exit_code == 1
    assert "Destino já existe" in result.output
    assert db_path.read_bytes() == original
    assert calls == []