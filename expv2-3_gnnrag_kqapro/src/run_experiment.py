"""Runs GNN-RAG over the same 30-question val.json sample used by expv2-1
(ToG) and expv2-2 (RoG) — same seed/n, same kb.json, same qwen3:14b, same
EM/F1 scoring — for direct comparability. See report.md for results.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gnnrag import answer_with_gnnrag, load_model  # noqa: E402
from kb import KB  # noqa: E402
from llm import OllamaClient  # noqa: E402
from metrics import exact_match, f1_score  # noqa: E402
from sample_questions import load_sample  # noqa: E402

CKPT_DIR = Path(__file__).resolve().parent.parent / "checkpoints"
RUNS_DIR = Path(__file__).resolve().parent.parent / "runs"
MODEL_NAME = "qwen3:14b"


def main() -> None:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device}")

    print("Loading KB + trained GNN + vocabs ...")
    kb = KB()
    gnn_model, entity2idx, relation2idx, word2idx = load_model(
        str(CKPT_DIR / "gnn.pt"), str(CKPT_DIR / "vocab.json"), device)

    client = OllamaClient()
    sample = load_sample(n=30, seed=0)
    print(f"Running GNN-RAG on {len(sample)} questions ...")

    run_dir = RUNS_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    em_sum = f1_sum = 0.0
    n_grounded = 0
    t0 = time.time()
    for i, item in enumerate(sample, 1):
        question, gold = item["question"], item["answer"]
        result = answer_with_gnnrag(
            client, MODEL_NAME, kb, gnn_model, entity2idx, relation2idx, word2idx, question, device)
        em = exact_match(result["answer"], gold)
        f1 = f1_score(result["answer"], gold)
        em_sum += em
        f1_sum += f1
        if not result["no_topic_entity"] and result["paths"]:
            n_grounded += 1
        rows.append({
            "question": question, "gold": gold, "answer": result["answer"],
            "em": em, "f1": f1, "topic_entities": result["topic_entities"],
            "candidates": result.get("candidates", []), "paths": result["paths"],
            "no_topic_entity": result["no_topic_entity"],
        })
        print(f"[{i}/{len(sample)}] EM={em} F1={f1:.2f} | {question[:70]}")

    elapsed = time.time() - t0
    n = len(sample)
    summary = {
        "model": MODEL_NAME, "n": n, "em": em_sum / n, "f1": f1_sum / n,
        "grounded": n_grounded, "elapsed_s": elapsed,
    }
    print(f"\nEM={summary['em']:.3f}  F1={summary['f1']:.3f}  grounded={n_grounded}/{n}  ({elapsed:.0f}s)")

    with open(run_dir / "results.jsonl", "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Wrote results to {run_dir}")


if __name__ == "__main__":
    main()
