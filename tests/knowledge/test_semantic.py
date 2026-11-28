"""Direct tests using the real pinned CPU model and a temporary passage cache."""

from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.knowledge import semantic
from evaluate_dev import verify_citation


class SemanticTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.enterContext(patch.object(semantic, "CACHE_DIR", self.temp / "vectors"))

    def test_ranking_and_public_contract(self):
        query = "Greenview Services"
        ranks = semantic.rank(query=query)
        self.assertEqual(len({p["chunk_id"] for _, p in ranks}), 6)
        scores = [score for score, _ in ranks]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for score, passage in ranks:
            self.assertLessEqual(abs(score), 1.000001)
            verify_citation(passage)
        for limit in (1, 3):
            expected = [p for score, p in ranks[:limit] if score >= semantic.MIN_COSINE]
            self.assertEqual(semantic.retrieve(query=query, limit=limit), expected)
        with self.assertRaises(ValueError):
            semantic.retrieve(query=" ", limit=1)
        with self.assertRaises(ValueError):
            semantic.retrieve(query=query, limit=True)

    def test_vector_cache_reuse_and_invalidation(self):
        corpus = self.temp / "corpus"
        shutil.copytree(semantic.CORPUS, corpus)
        self.enterContext(patch.object(semantic, "CORPUS", corpus))
        query = "Greenview"
        with patch.object(semantic, "_encode", wraps=semantic._encode) as encoder:
            semantic.rank(query=query)
            semantic.rank(query=query)
            batches = [call.args[0] for call in encoder.call_args_list]
            self.assertEqual([len(batch) for batch in batches], [1, 6, 1])
            guide = corpus / "service_guide.md"
            guide.write_text(guide.read_text(encoding="utf-8") + "\nTemporary test edit.\n", encoding="utf-8")
            semantic.rank(query=query)
            self.assertEqual(len(encoder.call_args.args[0]), 6)
        self.assertEqual(len(list(semantic.CACHE_DIR.glob("*.npy"))), 2)
        self.assertNotEqual(semantic._cache_key(batches[1], "old"), semantic._cache_key(batches[1], "new"))
