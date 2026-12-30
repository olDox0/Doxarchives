"""Regression tests for explicit PatternStore decompression."""
import unittest
from unittest.mock import patch

from src.houses.thoth_engine import pattern_codec as codec


class FakeDctx:
    def decompress(self, data):
        return data


class FakeStore:
    is_loaded = True

    def decode(self, data):
        return "decoded:" + data.decode("utf-8")


class PatternCodecTests(unittest.TestCase):
    def test_explicit_store_bypasses_singleton(self):
        with patch.object(codec, "get_store", side_effect=AssertionError):
            result = codec.decompress(codec.FLAG_PATTERN + b"abc", FakeDctx(), FakeStore())
        self.assertEqual(result, "decoded:abc")

    def test_missing_explicit_store_raises(self):
        with self.assertRaises(RuntimeError):
            codec.decompress(codec.FLAG_PATTERN + b"abc", FakeDctx(), None)

    def test_legacy_and_empty(self):
        self.assertEqual(codec.decompress(codec.FLAG_LEGACY + b"hello", FakeDctx()), "hello")
        self.assertEqual(codec.decompress(b"", FakeDctx()), "")

    def test_raw_zstd_frame(self):
        blob = codec.ZSTD_MAGIC + b"hello"
        self.assertEqual(codec.decompress(blob, FakeDctx()), blob.decode("utf-8", errors="ignore"))

    def test_default_store(self):
        with patch.object(codec, "get_store", return_value=FakeStore()):
            self.assertEqual(codec.decompress(codec.FLAG_PATTERN + b"abc", FakeDctx()), "decoded:abc")


if __name__ == "__main__":
    unittest.main()
