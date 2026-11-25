"""Shared helper: full ancestor closure over KQA Pro's concept taxonomy.

kb.json's concepts form a DAG via their own 'instanceOf' field (a concept
can itself be instanceOf a broader parent concept, e.g. "animated feature
film" -> "feature film" -> "film"). Both profile_schema.py (counting) and
to_rdf.py (asserting rdf:type) need the FULL ancestor set of a concept, not
just its direct parent(s), so that a specific-but-correct type (e.g.
"animated feature film") satisfies a shape that only requires the broader
"film" — otherwise top-N domain/range induction and sh:class checks both
produce false positives purely from taxonomy granularity (see expv2_shacl's
report.md for worked examples: selenium/"named after", winnie the
pooh/"genre").
"""
from __future__ import annotations


def build_ancestor_closure(concepts: dict) -> dict[str, frozenset[str]]:
    """Returns {concept_id: frozenset of all ancestor concept ids, including itself}."""
    memo: dict[str, frozenset[str]] = {}

    def closure(cid: str, visiting: frozenset[str] = frozenset()) -> frozenset[str]:
        if cid in memo:
            return memo[cid]
        if cid in visiting or cid not in concepts:
            return frozenset({cid})
        parents = concepts[cid].get("instanceOf", [])
        result = {cid}
        for p in parents:
            result |= closure(p, visiting | {cid})
        result_f = frozenset(result)
        memo[cid] = result_f
        return result_f

    for cid in concepts:
        closure(cid)
    return memo
