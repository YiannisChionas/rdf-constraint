"""Converts a list of (subject_name, predicate, object_name) triples —
exactly what ToG (tog_triplets) / RoG (aware_reasoning_paths, flattened)
collect during a run — into an rdflib Graph for SHACL validation.

Same slugify convention as exp1_text_to_rdf/src/to_rdf.py (lowercase,
spaces -> "_", strip unsafe chars) so entity names that recur across
questions map to the same URI — which is also why we validate per question,
not merged (see shacl_poc/validate.py's docstring for why merging hides and
manufactures violations).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from rdflib import Graph, Literal, Namespace, RDF, RDFS, URIRef

from concepts import build_ancestor_closure

KQA = Namespace("http://example.org/kqa/")
ENT = Namespace("http://example.org/kqa/entity/")
_UNSAFE_RE = re.compile(r"[^A-Za-z0-9_]")
_KB_PATH = Path(__file__).resolve().parent.parent / "expv2-1_tog_kqapro" / "data" / "kb.json"


def slugify(name: str) -> str:
    s = name.strip().lower().replace(" ", "_")
    s = _UNSAFE_RE.sub("", s)
    return s or "unknown"


def slugify_predicate(name: str) -> str:
    # same rule, kept as its own function since predicates could in
    # principle need different treatment later (they don't, for now).
    return slugify(name)


@lru_cache(maxsize=1)
def _kb_lookup() -> dict:
    """Loaded once per process. Only used when triples_to_graph(typed=True)
    needs to resolve an entity name -> its instanceOf concepts, for the
    induced domain/range shapes (see profile_schema.py)."""
    kb = json.loads(_KB_PATH.read_text(encoding="utf-8"))
    name_to_id: dict[str, str] = {}
    for store in (kb["concepts"], kb["entities"]):
        for id_, obj in store.items():
            name_to_id.setdefault(obj["name"].lower(), id_)
    return {
        "concepts": kb["concepts"],
        "entities": kb["entities"],
        "name_to_id": name_to_id,
        "ancestors": build_ancestor_closure(kb["concepts"]),
    }


def triples_to_graph(triples: list[tuple[str, str, str]], typed: bool = False) -> Graph:
    """typed=True also asserts rdf:type kqa:concept_<name> triples from
    kb.json's own 'instanceOf', by looking the entity name back up (first
    match — a name->id lookup, same heuristic as src/kb.py's entity linker;
    homonyms are a known, accepted imprecision here, not a correctness
    requirement). Needed only to check the induced domain/range shapes;
    the base structural shapes (label cardinality, referential integrity)
    don't need it."""
    g = Graph()
    g.bind("kqa", KQA)
    g.bind("ent", ENT)

    lookup = _kb_lookup() if typed else None
    seen: set[URIRef] = set()

    def node(name: str) -> URIRef:
        uri = ENT[slugify(name)]
        if uri not in seen:
            seen.add(uri)
            g.add((uri, RDF.type, KQA.Entity))
            g.add((uri, RDFS.label, Literal(name)))
            if lookup is not None:
                eid = lookup["name_to_id"].get(name.lower())
                obj = lookup["entities"].get(eid) or lookup["concepts"].get(eid) if eid else None
                all_ancestors: set[str] = set()
                for cid in (obj.get("instanceOf", []) if obj else []):
                    all_ancestors |= lookup["ancestors"].get(cid, {cid})
                for cid in all_ancestors:
                    concept = lookup["concepts"].get(cid)
                    if concept:
                        g.add((uri, RDF.type, KQA[f"concept_{slugify(concept['name'])}"]))
        return uri

    for subj, pred, obj in triples:
        s, o = node(subj), node(obj)
        g.add((s, KQA[slugify_predicate(pred)], o))
    return g


def serialize_graph(g: Graph, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    g.serialize(destination=str(path), format="turtle")
