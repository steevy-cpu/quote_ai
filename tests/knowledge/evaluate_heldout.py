"""From the repository root: PYTHONPATH=. python3 -B tests/knowledge/evaluate_heldout.py"""

import json
from pathlib import Path

from app.knowledge import retrieval, semantic
from compare_semantic import describe_misses, ids, lexical_ranks
from evaluate_dev import verify_citation


CHECKPOINT = "60015509053de259cf466c24776dcfa194cf18f6"
CASES = Path(__file__).with_name("heldout_cases.json")


def evaluate(cases, retrieve, rank, cutoff):
    rows = {}
    verified = 0
    for case in cases:
        message = case["message"]
        top1 = retrieve(query=message, limit=1)
        top3 = retrieve(query=message, limit=3)
        for passage in top1 + top3:
            verify_citation(passage)
            verified += 1
        required = case["required"]
        scores = rank(message)
        misses = describe_misses(scores, required, cutoff)
        extras = [f"{p['chunk_id']} ({s:.4f})" for s, p in scores
                  if p["chunk_id"] in ids(top3) and p["chunk_id"] not in required]
        print(f"{case['id']} | {required} | {ids(top1)} | {ids(top3)} | {extras} | {misses}")
        rows[case["id"]] = ids(top3)
    print(f"Citations resolving to exact sections at both limits: {verified}/{verified}")
    return rows


def main():
    if (retrieval.MIN_COSINE, semantic.MIN_COSINE) != (0.20, 0.35):
        raise ValueError("The retriever cutoffs differ from the frozen evaluation settings.")
    primary = json.loads(CASES.read_text(encoding="utf-8"))
    q5 = next(case for case in primary if case["id"] == "Q5")
    diagnostic = q5["clauses"]
    q5["message"] = " ".join(clause["message"] for clause in diagnostic)
    q5["required"] = [chunk for clause in diagnostic for chunk in clause["required"]]

    print(f"Frozen retriever checkpoint {CHECKPOINT}")
    methods = (
        ("TF-IDF", retrieval.retrieve, lexical_ranks, retrieval.MIN_COSINE),
        ("MiniLM", semantic.retrieve, lambda query: semantic.rank(query=query), semantic.MIN_COSINE)
    )
    for group, cases in (("Primary", primary), ("Diagnostic", diagnostic)):
        for name, retrieve, rank, cutoff in methods:
            print(f"\n{group} — {name} >= {cutoff:.2f}")
            print("Case | Required | Actual @1 | Actual @3 | Extra @3 (cosine) | Missed @3 (raw rank and score)")
            rows = evaluate(cases, retrieve, rank, cutoff)
            if group == "Primary":
                complete = {case["id"] for case in cases if case["required"]
                            and set(case["required"]).issubset(rows[case["id"]])}
                print(f"All required Q1–Q5: {len(complete)}/5")
                print(f"Both required Q1 and Q3: {len(complete & {'Q1', 'Q3'})}/2")
                print(f"Q6 abstained: {rows['Q6'] == []}")
            else:
                print(f"Q5a retrieved SG-03 at 3: {'SG-03' in rows['Q5a']}")
                print(f"Q5b abstained: {rows['Q5b'] == []}")


if __name__ == "__main__":
    main()
