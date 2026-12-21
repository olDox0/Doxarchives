"""Top-k selection must match full stable sorting."""
import unittest
from src.houses.thoth_engine.federated.models import SearchResult
from src.houses.thoth_engine.federated.ranking import reciprocal_rank_fusion


class TopKTests(unittest.TestCase):
    def test_prefix_matches_full_ranking(self):
        rows = [SearchResult("s", i, f"title{i % 7}", f"path{i}", "") for i in range(100)]
        full = reciprocal_rank_fusion([rows, list(reversed(rows))], limit=100)
        for limit in (0, 1, 3, 10, 50, 100, 120):
            self.assertEqual(reciprocal_rank_fusion([rows, list(reversed(rows))], limit=limit),
                             full[:limit])


if __name__ == "__main__":
    unittest.main()
