"""Direct Python contract and corpus tests for the Greenview lexical retriever."""

from pathlib import Path
import re
import unittest

from app.knowledge.retrieval import retrieve
from evaluate_dev import verify_citation


class RetrievalTests(unittest.TestCase):
    def test_every_frozen_section_is_retrievable_and_citable(self):
        corpus = Path(__file__).resolve().parents[2] / "app/knowledge/corpus"
        expected = {
            "service_guide": ["SG-01", "SG-02", "SG-03", "SG-04"],
            "visit_quote_policies": ["VQ-01", "VQ-02"],
        }
        for document, ids in expected.items():
            markdown = (corpus / f"{document}.md").read_text(encoding="utf-8")
            sections = re.split(r"(?m)^## ", markdown)[1:]
            self.assertEqual([section.split(" · ", 1)[0] for section in sections], ids)
            for chunk_id, section in zip(ids, sections):
                with self.subTest(chunk_id=chunk_id):
                    body = section.split("\n", 1)[1].strip()
                    result = retrieve(query=body, limit=1)
                    self.assertEqual(len(result), 1)
                    self.assertEqual((result[0]["document_id"], result[0]["chunk_id"]), (document, chunk_id))
                    verify_citation(result[0])

    def test_no_known_terms_and_stopwords_only(self):
        for query in ("xyzzy", "what is it"):
            self.assertEqual(retrieve(query=query, limit=3), [])

    def test_limit_and_repeatable_ranking(self):
        query = "garden visits"
        matches = retrieve(query=query, limit=10)
        self.assertGreater(len(matches), 1)
        self.assertEqual(retrieve(query=query.upper(), limit=1), matches[:1])
        self.assertEqual(retrieve(query=query, limit=10), matches)
        matches[0]["source"] = "edited by caller"
        verify_citation(retrieve(query=query, limit=1)[0])

    def test_positive_integer_limit_and_nonblank_query(self):
        for limit in (True, 0, -1, 1.5, "3"):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                retrieve(query="garden visits", limit=limit)
        for query in (None, "", "  "):
            with self.subTest(query=query), self.assertRaises(ValueError):
                retrieve(query=query, limit=1)
        with self.assertRaises(TypeError):
            retrieve("garden visits", 1)

    def test_citation_check_detects_wrong_section_or_body(self):
        passage = retrieve(query="lawn mowing", limit=1)[0]
        for field in ("document_id", "chunk_id", "source", "text"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_citation({**passage, field: "wrong"})
