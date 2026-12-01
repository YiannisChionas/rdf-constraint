"""Builds GNN-RAG-style training examples from KQA Pro's train.json + kb.json.

GNN-RAG's own training data (WebQSP/CWQ) comes with a topic entity and a set
of gold answer entities already linked to KB nodes; the GNN is trained with
distant supervision (binary label per retrieved node: is it a gold answer).
KQA Pro's train.json only gives a gold answer *string* + a `program`/`sparql`
trace, not a pre-linked KB subgraph, so we derive the same shape ourselves:

1. Link topic entities the same way expv2-1 (ToG) / expv2-2 (RoG) do —
   longest-substring-match heuristic (kb.py's find_topic_entities).
2. BFS outward from the topic entities up to `max_hops`, collecting every
   entity reached and every relation edge between collected entities, capped
   at `max_nodes` (dense local subgraph — this is the simplified stand-in
   for GNN-RAG's PPR-based subgraph retrieval; documented simplification,
   not a literal reimplementation).
3. Label a node positive if its name matches the question's gold `answer`
   string (case-insensitive) and it ended up inside the retrieved subgraph.

Only questions with an entity-valued answer (answer string matches some
entity name in kb.json) are in scope — same category of question ToG/RoG
retrieval already targets; attribute/count/bool-answer questions are out of
scope for a GNN-RAG-style entity-scoring retriever, same as the real paper.
"""
from __future__ import annotations

import json
import sys
import time
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kb import KB  # noqa: E402

TRAIN_PATH = Path(__file__).resolve().parent.parent.parent / "expv2-1_tog_kqapro" / "data" / "train.json"


def bfs_subgraph(kb: KB, seed_ids: list[str], max_hops: int, max_nodes: int):
    """Returns (node_ids, edges) where edges is a list of
    (src_local_idx, predicate, dst_local_idx, direction)."""
    node_ids: list[str] = list(dict.fromkeys(seed_ids))
    node_pos = {eid: i for i, eid in enumerate(node_ids)}
    edges: list[tuple[int, str, int, str]] = []

    frontier = list(seed_ids)
    for _hop in range(max_hops):
        if not frontier or len(node_ids) >= max_nodes:
            break
        next_frontier: list[str] = []
        for eid in frontier:
            for rel in kb.neighbors(eid):
                tgt = rel["target_id"]
                if tgt not in kb.entities:
                    continue  # skip concept/attribute-value nodes, entities only
                if tgt not in node_pos:
                    if len(node_ids) >= max_nodes:
                        continue
                    node_pos[tgt] = len(node_ids)
                    node_ids.append(tgt)
                    next_frontier.append(tgt)
                edges.append((node_pos[eid], rel["predicate"], node_pos[tgt], rel["direction"]))
        frontier = next_frontier
    return node_ids, edges


def build_example(kb: KB, row: dict, max_hops: int = 2, max_nodes: int = 300) -> dict | None:
    answer = row["answer"]
    answer_eids = set(kb.entity_ids_by_name(answer))
    if not answer_eids:
        return None  # out of scope: not an entity-valued answer

    topic = kb.find_topic_entities(row["question"])
    if not topic:
        return None
    seed_ids = [eid for _name, eid in topic]

    node_ids, edges = bfs_subgraph(kb, seed_ids, max_hops, max_nodes)
    labels = [1 if nid in answer_eids else 0 for nid in node_ids]
    if sum(labels) == 0:
        return None  # answer not reachable within max_hops/max_nodes budget — no training signal

    return {
        "question": row["question"],
        "node_ids": node_ids,
        "node_names": [kb.name(n) for n in node_ids],
        "edges": edges,  # (src_idx, predicate, dst_idx, direction)
        "labels": labels,
        "n_seeds": len(seed_ids),
    }


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=200, help="how many train.json rows to scan")
    parser.add_argument("--max-hops", type=int, default=2)
    parser.add_argument("--max-nodes", type=int, default=300)
    parser.add_argument("--out", type=str, default=None)
    args = parser.parse_args()

    print(f"Loading kb.json ...", flush=True)
    t0 = time.time()
    kb = KB()
    print(f"  loaded {len(kb.entities)} entities, {len(kb.concepts)} concepts in {time.time()-t0:.1f}s")

    rows = json.loads(TRAIN_PATH.read_text(encoding="utf-8"))[: args.n]

    t0 = time.time()
    examples = []
    n_no_answer_entity = n_no_topic = n_no_signal = 0
    for row in rows:
        answer_eids = kb.entity_ids_by_name(row["answer"])
        if not answer_eids:
            n_no_answer_entity += 1
            continue
        topic = kb.find_topic_entities(row["question"])
        if not topic:
            n_no_topic += 1
            continue
        ex = build_example(kb, row, args.max_hops, args.max_nodes)
        if ex is None:
            n_no_signal += 1
            continue
        examples.append(ex)
    elapsed = time.time() - t0

    print(f"\nScanned {len(rows)} rows in {elapsed:.2f}s ({elapsed/len(rows)*1000:.1f} ms/row)")
    print(f"  usable examples:        {len(examples)}")
    print(f"  skipped, no entity answer: {n_no_answer_entity}")
    print(f"  skipped, no topic entity:  {n_no_topic}")
    print(f"  skipped, no signal in BFS: {n_no_signal}")
    if examples:
        avg_nodes = sum(len(e["node_ids"]) for e in examples) / len(examples)
        avg_edges = sum(len(e["edges"]) for e in examples) / len(examples)
        print(f"  avg subgraph size: {avg_nodes:.0f} nodes, {avg_edges:.0f} edges")

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            for ex in examples:
                f.write(json.dumps(ex, ensure_ascii=False) + "\n")
        print(f"\nWrote {len(examples)} examples to {out_path}")


if __name__ == "__main__":
    main()
