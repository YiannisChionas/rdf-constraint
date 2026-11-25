"""Validates the subgraphs retrieved by a ToG or RoG run (results.jsonl)
against shapes/kqa_pro_shapes.ttl — one graph PER QUESTION, never merged
(see to_rdf.py's docstring for why).

Usage:
    python validate.py ../expv2-1_tog_kqapro/runs/<ts>/results.jsonl --field tog_triplets
    python validate.py ../expv2-2_rog_kqapro/runs/<ts>/results.jsonl --field aware_reasoning_paths
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pyshacl import validate
from rdflib import Graph

from to_rdf import triples_to_graph

sys.stdout.reconfigure(encoding="utf-8")

SHAPES_PATH = Path(__file__).resolve().parent / "shapes" / "kqa_pro_shapes.ttl"
INDUCED_SHAPES_PATH = Path(__file__).resolve().parent / "shapes" / "kqa_induced_shapes.ttl"


def _flatten(raw_field: list) -> list[tuple[str, str, str]]:
    """ToG's tog_triplets is already a flat list of [s,p,o]. RoG's
    aware_reasoning_paths is a list of PATHS, each a list of [s,p,o] —
    flatten one level in that case."""
    if not raw_field:
        return []
    first = raw_field[0]
    if isinstance(first, list) and first and isinstance(first[0], list):
        return [tuple(t) for path in raw_field for t in path]
    return [tuple(t) for t in raw_field]


def main() -> None:
    parser = argparse.ArgumentParser(description="Per-question SHACL validation of ToG/RoG retrieved subgraphs.")
    parser.add_argument("results_jsonl", help="Path to a run's results.jsonl")
    parser.add_argument("--field", required=True, help="Field holding the triples, e.g. tog_triplets or aware_reasoning_paths")
    parser.add_argument("--induced", action="store_true", help="Also check the data-driven domain/range shapes (shapes/kqa_induced_shapes.ttl)")
    args = parser.parse_args()

    shapes_graph = Graph()
    shapes_graph.parse(SHAPES_PATH, format="turtle")
    if args.induced:
        if not INDUCED_SHAPES_PATH.exists():
            print(f"No {INDUCED_SHAPES_PATH} — run profile_schema.py first.")
            return
        shapes_graph.parse(INDUCED_SHAPES_PATH, format="turtle")

    rows = [json.loads(l) for l in open(args.results_jsonl, encoding="utf-8")]

    total_violations = total_warnings = 0
    checked = 0
    for row in rows:
        triples = _flatten(row.get(args.field, []))
        if not triples:
            continue
        checked += 1
        data_graph = triples_to_graph(triples, typed=args.induced)
        _, _, results_text = validate(
            data_graph, shacl_graph=shapes_graph, inference="none", abort_on_first=False, advanced=True
        )
        nv = results_text.count("Severity: sh:Violation")
        nw = results_text.count("Severity: sh:Warning")
        total_violations += nv
        total_warnings += nw
        if nv:
            print(f"--- {row.get('question', '?')[:70]} ({len(data_graph)} triples): violations={nv} ---")
            print(results_text)

    print(f"\nQuestions with a non-empty retrieved subgraph: {checked}/{len(rows)}")
    print(f"Total violations: {total_violations}")
    print(f"Total warnings: {total_warnings}")


if __name__ == "__main__":
    main()
