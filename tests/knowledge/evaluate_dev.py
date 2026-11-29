"""Run from the repository root: PYTHONPATH=. python3 -B tests/knowledge/evaluate_dev.py"""

from pathlib import Path
from typing import NamedTuple

from app.knowledge.retrieval import MIN_COSINE, retrieve


class Case(NamedTuple):
    question: str
    expected: tuple[str, ...]
    agent_note: str  # Context for human review only. Never scored.


CASES = (
    Case("Will you tidy the grass edges beside my walkway? What happens to the cuttings?",
         ("SG-02",), "Explain accessible-path edging and that clippings stay on the lawn."),
    Case("Can the cleanup crew take down a tree and truck away the branches?",
         ("SG-03",), "Explain the tree removal and hauling exclusions and the on-site pile."),
    Case("If I book a garden visit, will you buy and plant shrubs as well as weed the beds?",
         ("SG-04",), "Confirm hand-weeding and the visual check. Explain both plant exclusions."),
    Case("I need landscaping for a 2,500 sq. ft. property. Can you price it?",
         ("SG-01",), "Offer the three services and clarify the work before pricing."),
    Case("How much to cut 1,200 sq. ft. of measured lawn once? Does that cover edging the path?",
         ("SG-02",), "Explain accessible-path edging. Price lawn_mowing for 1200 sq_ft with calculate_quote."),
    Case("My lot is 4,000 sq. ft. How much to gather the fallen leaves?",
         ("SG-03",), "Ask for agreed hours or a staff estimate. Defer pricing."),
    Case("We agreed on three hours to gather the twigs into my leaf pile. What will it cost?",
         ("SG-03",), "Confirm small fallen twigs. Price yard_cleanup for 3 hours with calculate_quote."),
    Case("How much for two garden visits? Can you confirm the first for Friday?",
         ("SG-04", "VQ-02"), "Price garden_visit for 2 visits with calculate_quote. Staff must confirm Friday."),
    Case("The side gate is locked and it’s the only way into the beds. What do I need to arrange?",
         ("VQ-01",), "Ask the customer to arrange access to the work area."),
    Case("Do you serve ZIP code 02139?", (), "Coverage is undocumented. Ask staff to confirm."),
    Case("What would you charge me for canceling the day before?", (),
         "The fee is undocumented. Refer the question to staff."),
    Case("Is an on-site inspection mandatory before I can receive a quote?", (),
         "The inspection requirement is undocumented. Ask staff to clarify."),
)


def verify_citation(passage):
    """Resolve document, ID and citation against Markdown independently of the index."""
    if set(passage) != {"document_id", "chunk_id", "text", "source"}:
        raise ValueError(f"Unexpected passage fields: {passage.keys()}")
    document = passage["document_id"]
    if document not in ("service_guide", "visit_quote_policies"):
        raise ValueError(f"Unknown document: {document}")
    path = Path(__file__).resolve().parents[2] / "app/knowledge/corpus" / f"{document}.md"
    lines = path.read_text(encoding="utf-8").splitlines()
    heading = f"## {passage['chunk_id']} · {passage['source']}"
    if lines.count(heading) != 1:
        raise ValueError(f"Unresolved citation: {document}, {heading}")
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    if not passage["text"] or passage["text"] != "\n".join(lines[start:end]).strip():
        raise ValueError(f"Passage text differs from {document}, {heading}")


def main():
    print(f"Development retrieval | minimum cosine {MIN_COSINE:.2f} | agent actions untested")
    print("Case | Expected | Top 1 | Top 3 in rank order | Missing at 3 | Unexpected at 3")
    hits = {1: 0, 3: 0}
    supported = sum(bool(case.expected) for case in CASES)
    empty = 0
    verified = 0
    for number, case in enumerate(CASES, 1):
        ranks = {}
        for k in hits:
            passages = retrieve(query=case.question, limit=k)
            for passage in passages:
                verify_citation(passage)
                verified += 1
            ranks[k] = [passage["chunk_id"] for passage in passages]
            hits[k] += bool(set(case.expected).intersection(ranks[k]))
        if not case.expected and not ranks[3]:
            empty += 1
        missing = [chunk for chunk in case.expected if chunk not in ranks[3]]
        unexpected = [chunk for chunk in ranks[3] if chunk not in case.expected]
        print(" | ".join([str(number)] + [", ".join(ids) or "[]" for ids in
                         (case.expected, ranks[1], ranks[3], missing, unexpected)]))
        if number == 8:
            both_at_three = not missing

    for k, count in hits.items():
        print(f"Supported with at least one required passage at {k}: {count}/{supported}")
    print(f"Q8 both required passages at 3: {both_at_three}")
    print(f"Unsupported returning []: {empty}/{len(CASES) - supported}")
    print(f"Citation checks passed across both calls: {verified}/{verified}")


if __name__ == "__main__":
    main()
