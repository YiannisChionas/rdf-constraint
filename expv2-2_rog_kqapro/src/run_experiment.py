"""Runs baseline (qwen alone), naive few-shot RoG, and schema-aware RoG on
the same sample of val.json questions as expv2-1_tog_kqapro (same seed/n
against the same file -> bit-for-bit identical sample).

Usage: python -m src.run_experiment [n]   (run from expv2-2_rog_kqapro/ as cwd)
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

from .baseline import answer_directly
from .kb import KB
from .llm import OllamaClient
from .metrics import exact_match, f1_score
from .rog import answer_with_rog
from .sample_questions import load_sample

MODEL = "qwen3:14b"


def _stats(values: list[float]) -> dict | None:
    return {"mean": round(statistics.mean(values), 3), "min": round(min(values), 3), "max": round(max(values), 3)} if values else None


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    run_dir = Path("runs") / time.strftime("%Y%m%d_%H%M%S")
    run_dir.mkdir(parents=True)

    client = OllamaClient()
    kb = KB()
    sample = load_sample(n)

    rows = []
    results_path = run_dir / "results.jsonl"
    with open(results_path, "w", encoding="utf-8") as results_f:
        for i, row in enumerate(sample, 1):
            q, gold = row["question"], row["answer"]
            base = answer_directly(client, MODEL, q)
            naive = answer_with_rog(client, MODEL, kb, q, schema_aware=False, k=20)
            aware = answer_with_rog(client, MODEL, kb, q, schema_aware=True, k=20)
            rec = {
                "question": q,
                "gold": gold,
                "baseline_answer": base["answer"],
                "baseline_em": exact_match(base["answer"], gold),
                "baseline_f1": f1_score(base["answer"], gold),
                "naive_answer": naive["answer"],
                "naive_em": exact_match(naive["answer"], gold),
                "naive_f1": f1_score(naive["answer"], gold),
                "naive_plans": naive["plans"],
                "naive_n_paths": len(naive["reasoning_paths"]),
                "naive_no_topic_entity": naive["no_topic_entity"],
                "aware_answer": aware["answer"],
                "aware_em": exact_match(aware["answer"], gold),
                "aware_f1": f1_score(aware["answer"], gold),
                "aware_plans": aware["plans"],
                "aware_reasoning_paths": aware["reasoning_paths"],
                "aware_n_paths": len(aware["reasoning_paths"]),
                "aware_no_topic_entity": aware["no_topic_entity"],
                "aware_llm_calls": aware["llm_calls"],
            }
            rows.append(rec)
            results_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            results_f.flush()
            print(f"[{i}/{n}] base={rec['baseline_em']} naive={rec['naive_em']} "
                  f"aware={rec['aware_em']} (n_paths={rec['aware_n_paths']}) | {q[:55]}")

    no_topic_rows = [r for r in rows if r["aware_no_topic_entity"]]
    with_topic_rows = [r for r in rows if not r["aware_no_topic_entity"]]

    def agg(rs: list[dict], prefix: str) -> dict:
        if not rs:
            return {"n": 0, "em": None, "f1": None}
        return {
            "n": len(rs),
            "em": round(sum(r[f"{prefix}_em"] for r in rs) / len(rs), 3),
            "f1": round(sum(r[f"{prefix}_f1"] for r in rs) / len(rs), 3),
        }

    overall = {p: agg(rows, p) for p in ("baseline", "naive", "aware")}
    subset = {p: agg(with_topic_rows, p) for p in ("baseline", "naive", "aware")}
    n_naive_grounded = sum(1 for r in rows if r["naive_n_paths"] > 0)
    n_aware_grounded = sum(1 for r in rows if r["aware_n_paths"] > 0)

    lines = [
        "# expv2-2: RoG (naive vs. schema-aware few-shot) vs. baseline, on KQA Pro\n",
        f"- Model: {MODEL}",
        f"- Sample size: {n} (same seed/file as expv2-1_tog_kqapro -> identical questions)",
        f"- Questions with no linkable topic entity: {len(no_topic_rows)}/{n}\n",
        "## Overall (all questions)\n",
        "| | EM | F1 |",
        "|---|---|---|",
        f"| Baseline (qwen alone) | {overall['baseline']['em']} | {overall['baseline']['f1']} |",
        f"| RoG, naive few-shot (no schema shown) | {overall['naive']['em']} | {overall['naive']['f1']} |",
        f"| RoG, schema-aware few-shot | {overall['aware']['em']} | {overall['aware']['f1']} |\n",
        f"## Subset with a linkable topic entity (n={subset['baseline']['n']})\n",
        "| | EM | F1 |",
        "|---|---|---|",
        f"| Baseline (qwen alone) | {subset['baseline']['em']} | {subset['baseline']['f1']} |",
        f"| RoG, naive few-shot | {subset['naive']['em']} | {subset['naive']['f1']} |",
        f"| RoG, schema-aware few-shot | {subset['aware']['em']} | {subset['aware']['f1']} |\n",
        f"- Questions where naive planning retrieved >=1 real graph path: {n_naive_grounded}/{n}",
        f"- Questions where schema-aware planning retrieved >=1 real graph path: {n_aware_grounded}/{n}\n",
        "## Per-question detail\n",
    ]
    for r in rows:
        lines.append(
            f"- Q: {r['question']}\n"
            f"  gold={r['gold']!r} | baseline={r['baseline_answer']!r} (EM={r['baseline_em']}) | "
            f"naive={r['naive_answer']!r} (EM={r['naive_em']}, n_paths={r['naive_n_paths']}) | "
            f"aware={r['aware_answer']!r} (EM={r['aware_em']}, n_paths={r['aware_n_paths']})"
        )

    (run_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nOverall   baseline EM={overall['baseline']['em']}  naive EM={overall['naive']['em']}  aware EM={overall['aware']['em']}")
    print(f"Grounded (>=1 real path)   naive={n_naive_grounded}/{n}   aware={n_aware_grounded}/{n}")
    print(f"Wrote {run_dir}/results.jsonl and report.md")


if __name__ == "__main__":
    main()
