"""Regression tests for explicit dictionary paths in the Hades adapter."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from src.houses.thoth_engine.federated.hades_adapter import HadesAdapter
from src.houses.thoth_engine.federated.models import HadesSource


class HadesDictionaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / "test.db"
        self.db.touch()
        self.searcher = Mock()
        self.factory = Mock(return_value=self.searcher)

    def adapter(self, dictionary):
        source = HadesSource("test", self.db, dictionary)
        return HadesAdapter(source, searcher_factory=self.factory)

    def test_missing_explicit_dictionary_rejected(self):
        with self.assertRaises(FileNotFoundError):
            with self.adapter(self.root / "missing.zdict"):
                pass
        self.factory.assert_not_called()

    def test_directory_is_not_dictionary(self):
        with self.assertRaises(FileNotFoundError):
            with self.adapter(self.root):
                pass
        self.factory.assert_not_called()

    def test_existing_dictionary_forwarded(self):
        dictionary = self.root / "test.zdict"
        dictionary.touch()
        with self.adapter(dictionary):
            pass
        self.factory.assert_called_once_with(str(self.db), str(dictionary))
        self.searcher.close.assert_called_once()

    def test_no_dictionary_disables_implicit_scan(self):
        with self.adapter(None):
            pass
        self.factory.assert_called_once_with(str(self.db), "")
        self.searcher.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
