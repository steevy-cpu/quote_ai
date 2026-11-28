"""Section-level TF-IDF retrieval over the two approved Greenview documents."""

from collections import Counter
from functools import lru_cache
from math import hypot, log
from pathlib import Path
import re


CORPUS = Path(__file__).with_name("corpus")
DOCUMENTS = ("service_guide", "visit_quote_policies")
MIN_COSINE = 0.20
STOP_WORDS = frozenset("""
    a an and are as at be by can do does for from how i if in into is it its
    me my of on or our that the their them there these they this those to was
    we what when where which will with would you your
""".split())


def _terms(text):
    return Counter(word for word in re.findall(r"[a-z0-9_]+", text.lower())
                   if word not in STOP_WORDS)


def _unit_vector(counts, idf):
    weights = {term: (1 + log(count)) * idf[term]
               for term, count in counts.items() if term in idf}
    norm = hypot(*weights.values())
    return {term: weight / norm for term, weight in weights.items()}


@lru_cache(maxsize=1)
def _index():
    passages = []
    term_counts = []
    frequency = Counter()
    for document_id in DOCUMENTS:
        markdown = (CORPUS / f"{document_id}.md").read_text(encoding="utf-8")
        for section in markdown.split("\n## ")[1:]:
            heading, body = section.split("\n", 1)
            chunk_id, source = heading.split(" · ", 1)
            text = body.strip()
            passages.append(dict(document_id=document_id, chunk_id=chunk_id,
                                 text=text, source=source))
            # Index the section title and body, excluding repeated citation labels.
            title = source.split(", ", 1)[1]
            counts = _terms(f"{title} {text}")
            term_counts.append(counts)
            frequency.update(counts.keys())
    idf = {term: 1 + log((1 + len(passages)) / (1 + df))
           for term, df in frequency.items()}
    vectors = [_unit_vector(counts, idf) for counts in term_counts]
    return idf, list(zip(passages, vectors))


def retrieve(*, query: str, limit: int) -> list[dict[str, str]]:
    """Return cited passages at or above MIN_COSINE, strongest first."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a nonblank string")
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be a positive integer")

    idf, index = _index()
    query_vector = _unit_vector(_terms(query), idf)
    matches = []
    for passage, vector in index:
        score = sum(weight * vector.get(term, 0) for term, weight in query_vector.items())
        if score >= MIN_COSINE:
            matches.append((score, passage))
    matches.sort(key=lambda match: (-match[0], match[1]["chunk_id"]))
    return [passage.copy() for _, passage in matches[:limit]]
