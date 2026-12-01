"""GNN-RAG inference: retrieve a dense subgraph (same BFS as data_prep.py),
score every node with the trained GNN, take the top-K highest-scoring nodes
as candidate answers, reconstruct the shortest path from a topic entity to
each candidate, verbalize those paths, and hand them to qwen3:14b for the
final answer — the paper's own "plug-and-play" LLM-reasoning mode (no
fine-tuning of the LLM), matching ToG/RoG's reasoning-step design for
comparability.
"""
from __future__ import annotations

import re
import sys
from collections import deque
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import bfs_subgraph  # noqa: E402
from kb import KB  # noqa: E402
from llm import OllamaClient  # noqa: E402
from model import GNNReasoner  # noqa: E402
from vocab import load_vocabs, tokenize  # noqa: E402

REASONING_PROMPT = """Based on the reasoning paths, please answer the given question.

Reasoning Paths:
{paths}

Question: {question}

End your response with the final answer on its own line, in this exact
format:
ANSWER: <answer>
The <answer> must be ONLY the bare answer itself (a name, number, date,
or yes/no) — do not restate the question or add any other words.
Example: if the question is "Which city is bigger?" and the answer is
Paris, write exactly "ANSWER: Paris", not "ANSWER: Paris is bigger".
"""

_ANSWER_RE = re.compile(r"ANSWER:\s*(.+)", re.IGNORECASE)


def _extract_answer(raw_content: str) -> str:
    matches = _ANSWER_RE.findall(raw_content)
    if matches:
        return matches[-1].strip().strip(".")
    return raw_content.strip().splitlines()[-1].strip() if raw_content.strip() else ""


def load_model(checkpoint_path: str, vocab_path: str, device):
    ckpt = torch.load(checkpoint_path, map_location=device, weights_only=False)
    model = GNNReasoner(
        num_entities=ckpt["num_entities"],
        num_relations=ckpt["num_relations"],
        vocab_size=ckpt["vocab_size"],
        hidden_dim=ckpt["hidden_dim"],
        num_layers=ckpt["num_layers"],
    ).to(device)
    model.load_state_dict(ckpt["model_state"])
    model.eval()
    entity2idx, relation2idx, word2idx = load_vocabs(vocab_path)
    return model, entity2idx, relation2idx, word2idx


def _shortest_path(edges: list[tuple[int, str, int, str]], seed_idxs: list[int], target_idx: int):
    """BFS over the (undirected-for-traversal) subgraph edges to find the
    shortest chain of (subj_name, pred, obj_name)-shaped steps from any seed
    node to target_idx. Runs one single-source BFS per seed (not a merged
    multi-source BFS) so that a path BETWEEN two seeds — e.g. "connection
    between A and B" questions, where both A and B get linked as topic
    entities but B is also the correct answer — can still be found; a
    multi-source BFS would mark every seed as an already-visited root and
    never discover an edge connecting two of them. Returns the shortest
    chain found across all seeds, or None if target_idx is unreachable
    from every seed (shouldn't happen since target was reached by the same
    BFS that built the subgraph)."""
    adj: dict[int, list[tuple[int, tuple]]] = {}
    for src, pred, dst, direction in edges:
        adj.setdefault(src, []).append((dst, (src, pred, dst, direction)))
        adj.setdefault(dst, []).append((src, (src, pred, dst, direction)))

    best_chain = None
    for seed in seed_idxs:
        if seed == target_idx:
            continue
        visited = {seed}
        parent: dict[int, tuple[int, tuple]] = {}
        q = deque([seed])
        while q:
            cur = q.popleft()
            if cur == target_idx:
                break
            for nxt, edge in adj.get(cur, []):
                if nxt not in visited:
                    visited.add(nxt)
                    parent[nxt] = (cur, edge)
                    q.append(nxt)
        if target_idx not in parent:
            continue
        chain = []
        node = target_idx
        while node in parent:
            prev, (src, pred, dst, direction) = parent[node]
            chain.append((src, pred, dst, direction))
            node = prev
        chain.reverse()
        if best_chain is None or len(chain) < len(best_chain):
            best_chain = chain
    return best_chain


def answer_with_gnnrag(
    client: OllamaClient,
    model_name: str,
    kb: KB,
    gnn_model,
    entity2idx: dict,
    relation2idx: dict,
    word2idx: dict,
    question: str,
    device,
    top_k: int = 3,
    max_hops: int = 2,
    max_nodes: int = 300,
) -> dict:
    topic_entities = kb.find_topic_entities(question)
    if not topic_entities:
        result = client.chat(
            model=model_name,
            messages=[{"role": "user", "content": REASONING_PROMPT.format(question=question, paths="(none)")}],
            temperature=0.0, think=False,
        )
        return {"answer": _extract_answer(result.content), "raw_content": result.content,
                "no_topic_entity": True, "topic_entities": [], "candidates": [], "paths": []}

    seed_ids = [eid for _, eid in topic_entities]
    node_ids, edges = bfs_subgraph(kb, seed_ids, max_hops, max_nodes)
    seed_idxs = [node_ids.index(eid) for eid in seed_ids if eid in node_ids]

    node_idx_t = torch.tensor([entity2idx[n] for n in node_ids], dtype=torch.long, device=device)
    if edges:
        edge_src = torch.tensor([e[0] for e in edges], dtype=torch.long, device=device)
        edge_dst = torch.tensor([e[2] for e in edges], dtype=torch.long, device=device)
        edge_rel = torch.tensor([relation2idx.get(f"{e[1]}|{e[3]}", 0) for e in edges], dtype=torch.long, device=device)
    else:
        edge_src = torch.zeros(0, dtype=torch.long, device=device)
        edge_dst = torch.zeros(0, dtype=torch.long, device=device)
        edge_rel = torch.zeros(0, dtype=torch.long, device=device)
    word_ids = torch.tensor([word2idx.get(w, 0) for w in tokenize(question)] or [0], dtype=torch.long, device=device)

    with torch.no_grad():
        scores = gnn_model(node_idx_t, edge_src, edge_dst, edge_rel, word_ids)

    # Don't exclude seed nodes from ranking: training labels a seed entity
    # positive whenever it IS the gold answer (e.g. "connection between A
    # and B" questions, where B is linked as a second topic entity but is
    # also the correct answer) — excluding seeds here would be inconsistent
    # with how the model was trained and silently loses those cases.
    ranked = sorted(
        range(len(node_ids)),
        key=lambda i: scores[i].item(), reverse=True,
    )
    candidate_idxs = ranked[:top_k]

    paths = []
    for cand_idx in candidate_idxs:
        chain = _shortest_path(edges, seed_idxs, cand_idx)
        if chain:
            paths.append([
                (kb.name(node_ids[s]), pred, kb.name(node_ids[d])) if direction == "forward"
                else (kb.name(node_ids[d]), pred, kb.name(node_ids[s]))
                for s, pred, d, direction in chain
            ])

    paths_str = "\n".join(
        "- " + " -> ".join([chain[0][0]] + [f"{p} -> {o}" for _, p, o in chain])
        for chain in paths
    ) if paths else "(none)"

    result = client.chat(
        model=model_name,
        messages=[{"role": "user", "content": REASONING_PROMPT.format(question=question, paths=paths_str)}],
        temperature=0.0, think=False,
    )
    return {
        "answer": _extract_answer(result.content),
        "raw_content": result.content,
        "no_topic_entity": False,
        "topic_entities": [name for name, _ in topic_entities],
        "candidates": [kb.name(node_ids[i]) for i in candidate_idxs],
        "candidate_scores": [round(scores[i].item(), 4) for i in candidate_idxs],
        "paths": paths,
    }
