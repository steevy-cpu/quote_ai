"""Compare the real local CPU encoder with the unchanged Phase 2A retriever."""

from app.knowledge import retrieval, semantic
from evaluate_dev import CASES, verify_citation


CUTOFFS = (0.25, 0.35, 0.45)


def lexical_ranks(query):
    """Diagnostic scores using the frozen index, including below-cutoff passages."""
    idf, index = retrieval._index()
    terms = retrieval._unit_vector(retrieval._terms(query), idf)
    scored = []
    for passage, vector in index:
        score = sum(weight * vector.get(token, 0) for token, weight in terms.items())
        scored.append((score, passage))
    return sorted(scored, key=lambda pair: (-pair[0], pair[1]["chunk_id"]))


def ids(passages):
    return [passage["chunk_id"] for passage in passages]


def describe_misses(ranks, expected, cutoff):
    reasons = []
    for position, (score, passage) in enumerate(ranks, 1):
        chunk = passage["chunk_id"]
        if chunk in expected and (position > 3 or score < cutoff):
            problems = []
            if position > 3:
                problems.append("outside top 3")
            if score < cutoff:
                problems.append("below cutoff")
            reasons.append(f"{chunk} #{position} {score:.3f} ({', '.join(problems)})")
    return ", ".join(reasons) or "—"


def main():
    rows = {"TF-IDF": []}
    rows.update({cutoff: [] for cutoff in CUTOFFS})
    comparisons = []
    print("Development questions, semantic cosine scores before cutoff (all six)")
    for number, case in enumerate(CASES, 1):
        ranks = semantic.rank(query=case.question)
        for _, passage in ranks:
            verify_citation(passage)
        print(number, " ".join(f"{p['chunk_id']}={score:.3f}" for score, p in ranks))
        lexical = [retrieval.retrieve(query=case.question, limit=k) for k in (1, 3)]
        rows["TF-IDF"].append(lexical)
        for cutoff in CUTOFFS:
            results = [[p for score, p in ranks[:k] if score >= cutoff] for k in (1, 3)]
            if cutoff == semantic.MIN_COSINE:
                actual = [semantic.retrieve(query=case.question, limit=k) for k in (1, 3)]
                if actual != results:
                    raise ValueError(f"Semantic entry point disagrees with ranking for Q{number}")
                results = actual
            rows[cutoff].append(results)
        sem = rows[semantic.MIN_COSINE][-1]
        comparisons.append((number, list(case.expected), ids(lexical[1]), ids(sem[1]),
                            describe_misses(lexical_ranks(case.question), case.expected, retrieval.MIN_COSINE),
                            describe_misses(ranks, case.expected, semantic.MIN_COSINE)))

    print("\nMethod | any@1 | any@3 | all@3 | unsupported empty | verified citations at 1 and 3")
    for method, cases in rows.items():
        first = any_three = all_three = empty = verified = 0
        for case, (one, three) in zip(CASES, cases, strict=True):
            for passage in one + three:
                verify_citation(passage)
                verified += 1
            required = set(case.expected)
            if required:
                first += bool(required.intersection(ids(one)))
                any_three += bool(required.intersection(ids(three)))
                all_three += required.issubset(ids(three))
            else:
                empty += not three
        print(f"{method} | {first}/9 | {any_three}/9 | {all_three}/9 | {empty}/3 | {verified}/{verified}")
    print(f"\nQ | Expected | TF-IDF | Semantic {semantic.MIN_COSINE:.2f} | TF-IDF misses | Semantic misses")
    for row in comparisons:
        print(" | ".join(str(column) for column in row))


if __name__ == "__main__":
    main()
