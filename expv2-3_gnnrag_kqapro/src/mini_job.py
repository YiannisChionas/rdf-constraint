"""Mini job: time a handful of REAL GNN training steps on GPU, extrapolate
how long a full training run would take, BEFORE committing to it.

Measures three phases separately since they scale differently with n:
  1. Data prep (BFS subgraph extraction from train.json + kb.json) — CPU-only.
  2. Vocab build (entity/relation/word ids) — CPU-only, ~one-time cost.
  3. GPU train step (forward + backward + optimizer step) per example — this
     is the one that actually dominates a full run and that we extrapolate.

Usage: python mini_job.py --n-prep 300 --n-train 40 --epochs 1 --full-n 5000 --full-epochs 5
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import build_example  # noqa: E402
from kb import KB  # noqa: E402
from model import GNNReasoner  # noqa: E402

TRAIN_PATH = Path(__file__).resolve().parent.parent.parent / "expv2-1_tog_kqapro" / "data" / "train.json"
_WORD_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n-prep", type=int, default=300, help="rows to scan for data prep timing")
    parser.add_argument("--n-train", type=int, default=40, help="usable examples to actually train on for GPU timing")
    parser.add_argument("--epochs", type=int, default=1, help="epochs to run during the mini job itself")
    parser.add_argument("--full-n", type=int, default=5000, help="target full-run example count, for extrapolation")
    parser.add_argument("--full-epochs", type=int, default=5, help="target full-run epoch count, for extrapolation")
    parser.add_argument("--hidden-dim", type=int, default=128)
    parser.add_argument("--num-layers", type=int, default=3)
    args = parser.parse_args()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device}" + (f" ({torch.cuda.get_device_name(0)})" if device.type == "cuda" else ""))

    # --- Phase 1: data prep timing ---
    print(f"\n[1/3] Data prep: scanning {args.n_prep} rows of train.json ...")
    t0 = time.time()
    kb = KB()
    kb_load_s = time.time() - t0

    rows = json.loads(TRAIN_PATH.read_text(encoding="utf-8"))[: args.n_prep]
    t0 = time.time()
    examples = []
    for row in rows:
        ex = build_example(kb, row)
        if ex is not None:
            examples.append(ex)
    prep_elapsed = time.time() - t0
    prep_ms_per_row = prep_elapsed / len(rows) * 1000
    yield_rate = len(examples) / len(rows)
    print(f"  kb.json load: {kb_load_s:.1f}s (one-time)")
    print(f"  scanned {len(rows)} rows in {prep_elapsed:.2f}s ({prep_ms_per_row:.2f} ms/row)")
    print(f"  usable examples: {len(examples)} (yield rate {yield_rate:.1%})")

    if len(examples) < args.n_train:
        print(f"  (only {len(examples)} usable examples found, using all of them for GPU timing)")
    train_examples = examples[: args.n_train]
    if not train_examples:
        print("No usable training examples found in the prep sample — aborting mini job.")
        return

    # --- Phase 2: vocab build ---
    print(f"\n[2/3] Building vocabs over {len(train_examples)} examples ...")
    t0 = time.time()
    entity_ids = sorted(kb.entities.keys())
    entity2idx = {eid: i for i, eid in enumerate(entity_ids)}

    relation_names: set[str] = set()
    for ex in train_examples:
        for _s, pred, _o, direction in ex["edges"]:
            relation_names.add(f"{pred}|{direction}")
    relation2idx = {r: i for i, r in enumerate(sorted(relation_names))}

    vocab_size = 8000
    word2idx: dict[str, int] = {}
    for ex in train_examples:
        for w in tokenize(ex["question"]):
            if w not in word2idx and len(word2idx) < vocab_size - 1:
                word2idx[w] = len(word2idx) + 1  # 0 reserved for OOV/padding

    vocab_elapsed = time.time() - t0
    print(f"  {len(entity2idx)} entities, {len(relation2idx)} relation types, {len(word2idx)} words in {vocab_elapsed:.2f}s")

    def to_tensors(ex: dict):
        node_idx = torch.tensor([entity2idx[n] for n in ex["node_ids"]], dtype=torch.long, device=device)
        if ex["edges"]:
            edge_src = torch.tensor([e[0] for e in ex["edges"]], dtype=torch.long, device=device)
            edge_dst = torch.tensor([e[2] for e in ex["edges"]], dtype=torch.long, device=device)
            edge_rel = torch.tensor(
                [relation2idx[f"{e[1]}|{e[3]}"] for e in ex["edges"]], dtype=torch.long, device=device
            )
        else:
            edge_src = torch.zeros(0, dtype=torch.long, device=device)
            edge_dst = torch.zeros(0, dtype=torch.long, device=device)
            edge_rel = torch.zeros(0, dtype=torch.long, device=device)
        word_ids = torch.tensor(
            [word2idx.get(w, 0) for w in tokenize(ex["question"])] or [0], dtype=torch.long, device=device
        )
        labels = torch.tensor(ex["labels"], dtype=torch.float32, device=device)
        return node_idx, edge_src, edge_dst, edge_rel, word_ids, labels

    tensor_examples = [to_tensors(ex) for ex in train_examples]

    # --- Phase 3: GPU train step timing ---
    print(f"\n[3/3] Timing {args.epochs} epoch(s) x {len(tensor_examples)} examples on {device} ...")
    model = GNNReasoner(
        num_entities=len(entity2idx),
        num_relations=max(len(relation2idx), 1),
        vocab_size=vocab_size,
        hidden_dim=args.hidden_dim,
        num_layers=args.num_layers,
    ).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
    loss_fn = torch.nn.BCEWithLogitsLoss()

    # warm-up step (first CUDA kernel launch / cuDNN autotune is not representative)
    node_idx, edge_src, edge_dst, edge_rel, word_ids, labels = tensor_examples[0]
    scores = model(node_idx, edge_src, edge_dst, edge_rel, word_ids)
    loss = loss_fn(scores, labels)
    optimizer.zero_grad()
    loss.backward()
    optimizer.step()
    if device.type == "cuda":
        torch.cuda.synchronize()

    t0 = time.time()
    total_loss = 0.0
    n_steps = 0
    for _epoch in range(args.epochs):
        for node_idx, edge_src, edge_dst, edge_rel, word_ids, labels in tensor_examples:
            scores = model(node_idx, edge_src, edge_dst, edge_rel, word_ids)
            loss = loss_fn(scores, labels)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            total_loss += loss.item()
            n_steps += 1
    if device.type == "cuda":
        torch.cuda.synchronize()
    train_elapsed = time.time() - t0
    ms_per_step = train_elapsed / n_steps * 1000
    print(f"  {n_steps} steps in {train_elapsed:.2f}s ({ms_per_step:.1f} ms/step), avg loss {total_loss/n_steps:.4f}")

    # --- Extrapolation ---
    print(f"\n=== Extrapolation to full run: {args.full_n} examples x {args.full_epochs} epochs ===")
    full_prep_s = args.full_n / yield_rate * prep_ms_per_row / 1000 if yield_rate > 0 else float("inf")
    full_train_s = args.full_n * args.full_epochs * ms_per_step / 1000
    total_s = kb_load_s + full_prep_s + vocab_elapsed * (args.full_n / len(train_examples)) + full_train_s

    def fmt(s: float) -> str:
        if s < 60:
            return f"{s:.0f}s"
        if s < 3600:
            return f"{s/60:.1f} min"
        return f"{s/3600:.2f} h"

    print(f"  data prep (scanning ~{args.full_n/yield_rate:.0f} raw rows to get {args.full_n} usable): {fmt(full_prep_s)}")
    print(f"  vocab build (scaled):  {fmt(vocab_elapsed * (args.full_n / len(train_examples)))}")
    print(f"  GPU training:          {fmt(full_train_s)}  ({args.full_n} ex x {args.full_epochs} epochs x {ms_per_step:.1f} ms/step)")
    print(f"  TOTAL ESTIMATED:       {fmt(total_s)}")


if __name__ == "__main__":
    main()
