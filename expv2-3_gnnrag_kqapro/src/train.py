"""Full training run for the GNN-RAG retriever (see model.py's docstring for
the ReaRev-vs-ours simplification note). Loads the cached examples from
data_prep.py's --out jsonl, builds vocabs, trains on GPU, saves a checkpoint
+ vocabs that gnnrag.py (inference) loads for the actual KQA Pro evaluation.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kb import KB  # noqa: E402
from model import GNNReasoner  # noqa: E402
from vocab import build_entity_vocab, build_relation_vocab, build_word_vocab, save_vocabs, tokenize  # noqa: E402

RUNS_DIR = Path(__file__).resolve().parent.parent / "runs"
CKPT_DIR = Path(__file__).resolve().parent.parent / "checkpoints"


def to_tensors(ex: dict, entity2idx: dict, relation2idx: dict, word2idx: dict, device) -> tuple:
    node_idx = torch.tensor([entity2idx[n] for n in ex["node_ids"]], dtype=torch.long, device=device)
    if ex["edges"]:
        edge_src = torch.tensor([e[0] for e in ex["edges"]], dtype=torch.long, device=device)
        edge_dst = torch.tensor([e[2] for e in ex["edges"]], dtype=torch.long, device=device)
        edge_rel = torch.tensor(
            [relation2idx.get(f"{e[1]}|{e[3]}", 0) for e in ex["edges"]], dtype=torch.long, device=device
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--examples", type=str, default=str(RUNS_DIR / "train_examples.jsonl"))
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--dev-size", type=int, default=500)
    parser.add_argument("--hidden-dim", type=int, default=128)
    parser.add_argument("--num-layers", type=int, default=3)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--checkpoint", type=str, default=str(CKPT_DIR / "gnn.pt"))
    parser.add_argument("--vocab-out", type=str, default=str(CKPT_DIR / "vocab.json"))
    parser.add_argument("--log-every", type=int, default=2000)
    args = parser.parse_args()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device}" + (f" ({torch.cuda.get_device_name(0)})" if device.type == "cuda" else ""))

    print("Loading KB + cached examples ...")
    kb = KB()
    examples = [json.loads(l) for l in open(args.examples, encoding="utf-8")]
    rng = random.Random(args.seed)
    rng.shuffle(examples)
    dev_examples = examples[: args.dev_size]
    train_examples = examples[args.dev_size :]
    print(f"  {len(train_examples)} train, {len(dev_examples)} dev examples")

    entity2idx = build_entity_vocab(kb)
    relation2idx = build_relation_vocab(train_examples)
    word2idx = build_word_vocab(train_examples)
    print(f"  vocab sizes: {len(entity2idx)} entities, {len(relation2idx)} relations, {len(word2idx)} words")

    model = GNNReasoner(
        num_entities=len(entity2idx),
        num_relations=len(relation2idx),
        vocab_size=8000,
        hidden_dim=args.hidden_dim,
        num_layers=args.num_layers,
    ).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr)
    loss_fn = torch.nn.BCEWithLogitsLoss()

    def run_eval(examples_subset: list[dict]) -> float:
        model.eval()
        total = 0.0
        with torch.no_grad():
            for ex in examples_subset:
                node_idx, edge_src, edge_dst, edge_rel, word_ids, labels = to_tensors(
                    ex, entity2idx, relation2idx, word2idx, device)
                scores = model(node_idx, edge_src, edge_dst, edge_rel, word_ids)
                total += loss_fn(scores, labels).item()
        model.train()
        return total / max(len(examples_subset), 1)

    print(f"\nTraining {args.epochs} epoch(s) on {len(train_examples)} examples ...")
    t_start = time.time()
    step = 0
    running_loss = 0.0
    for epoch in range(1, args.epochs + 1):
        rng.shuffle(train_examples)
        t_epoch = time.time()
        for ex in train_examples:
            node_idx, edge_src, edge_dst, edge_rel, word_ids, labels = to_tensors(
                ex, entity2idx, relation2idx, word2idx, device)
            scores = model(node_idx, edge_src, edge_dst, edge_rel, word_ids)
            loss = loss_fn(scores, labels)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            running_loss += loss.item()
            step += 1
            if step % args.log_every == 0:
                elapsed = time.time() - t_start
                print(f"  step {step} | epoch {epoch} | avg train loss (last {args.log_every}): "
                      f"{running_loss / args.log_every:.4f} | {elapsed:.0f}s elapsed")
                running_loss = 0.0
        dev_loss = run_eval(dev_examples)
        print(f"-- epoch {epoch} done in {time.time() - t_epoch:.0f}s | dev loss: {dev_loss:.4f}")

    total_elapsed = time.time() - t_start
    print(f"\nTraining finished in {total_elapsed:.0f}s ({total_elapsed/60:.1f} min), {step} total steps")

    Path(args.checkpoint).parent.mkdir(parents=True, exist_ok=True)
    torch.save({
        "model_state": model.state_dict(),
        "hidden_dim": args.hidden_dim,
        "num_layers": args.num_layers,
        "num_entities": len(entity2idx),
        "num_relations": len(relation2idx),
        "vocab_size": 8000,
    }, args.checkpoint)
    save_vocabs(args.vocab_out, entity2idx, relation2idx, word2idx)
    print(f"Saved checkpoint to {args.checkpoint}")
    print(f"Saved vocabs to {args.vocab_out}")


if __name__ == "__main__":
    main()
