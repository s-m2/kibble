#!/usr/bin/env python3
"""Analyze eval results and generate markdown report."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path


def hit_at_k(hits: list[dict], expect: list[str], k: int) -> bool:
    """Check if any expected path appears in top-k hits."""
    top_k_paths = [h["path"] for h in hits[:k]]
    return any(exp in top_k_paths for exp in expect)


def mrr_at_k(hits: list[dict], expect: list[str], k: int) -> float:
    """Mean Reciprocal Rank at k."""
    for i, h in enumerate(hits[:k], 1):
        if any(exp == h["path"] or h["path"].endswith(exp) for exp in expect):
            return 1.0 / i
    return 0.0


def load_questions(path: Path) -> dict:
    import tomllib

    with path.open("rb") as f:
        data = tomllib.load(f)
    return {q["id"]: q for q in data["question"]}


def print_metrics_table(
    configs: list[str],
    config_results: dict[str, list[dict]],
    questions: dict,
    title: str = "",
) -> None:
    """Print a markdown metrics table for given configs and results."""
    if title:
        print(f"### {title}")
        print()

    header = "| Config | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |"
    print(header)
    print("|" + "|".join(["---"] * 6) + "|")

    for config_name in configs:
        results = config_results.get(config_name, [])
        if not results:
            continue

        hit1 = hit3 = hit5 = hit10 = 0
        mrr_sum = 0.0
        total = len(results)

        for r in results:
            q = questions[r["question_id"]]
            expect = q["expect"]
            hits = r["hits"]

            if hit_at_k(hits, expect, 1):
                hit1 += 1
            if hit_at_k(hits, expect, 3):
                hit3 += 1
            if hit_at_k(hits, expect, 5):
                hit5 += 1
            if hit_at_k(hits, expect, 10):
                hit10 += 1
            mrr_sum += mrr_at_k(hits, expect, 10)

        print(
            f"| {config_name} | {hit1 / total:.2f} | {hit3 / total:.2f} | "
            f"{hit5 / total:.2f} | {hit10 / total:.2f} | {mrr_sum / total:.3f} |"
        )

    print()


def main():
    if len(sys.argv) < 3:
        print("Usage: analyze.py <results.json> <questions.toml>")
        sys.exit(1)

    results_path = Path(sys.argv[1])
    questions_path = Path(sys.argv[2])

    with results_path.open() as f:
        data = json.load(f)

    questions = load_questions(questions_path)

    results = data["results"]
    repo = data["repo"]
    sha = data["sha"]
    embedder_id = data["embedder_id"]

    by_config = defaultdict(list)
    by_kind = defaultdict(list)

    for r in results:
        by_config[r["config_name"]].append(r)
        by_kind[r["kind"]].append(r)

    configs = sorted(by_config.keys())

    print(f"# Eval Results: {repo} @ {sha[:12]}")
    print(f"Embedder: {embedder_id}")
    print(f"Questions: {len(questions)}")
    print(f"Configs: {len(configs)}")
    print()

    # Overall metrics table
    print("## Overall Metrics (hit@k, MRR@10)")
    print()
    print_metrics_table(configs, by_config, questions)

    # Per-kind breakdown
    print("## Per-Kind Breakdown")
    print()

    for kind in [
        "natural",
        "identifier",
        "usage",
        "cross-file",
        "config",
        "caller",
        "dependency",
        "impact",
    ]:
        kind_results = by_kind[kind]
        if not kind_results:
            continue

        print(f"### {kind} ({len(kind_results)} questions)")
        print()
        kind_by_config = {c: [r for r in kind_results if r["config_name"] == c] for c in configs}
        print_metrics_table(configs, kind_by_config, questions)
        print()

    print("## Ablation Analysis (hybrid baseline vs. each switch off)")
    print()
    hybrid_results = by_config.get("hybrid", [])

    ablation_configs = [
        "hybrid-no_shape_weighting",
        "hybrid-no_drop_stopwords",
        "hybrid-no_expand_identifiers",
        "hybrid-no_tag_weights",
        "hybrid-no_max_per_file",
        "hybrid-no_collapse_overlaps",
    ]

    print("| Ablation | hit@1 Δ | hit@3 Δ | hit@5 Δ | hit@10 Δ | MRR@10 Δ |")
    print("|" + "|".join(["---"] * 6) + "|")

    for ablated in ablation_configs:
        ablated_results = by_config.get(ablated, [])
        if not hybrid_results or not ablated_results:
            continue

        # Match by question_id
        hybrid_by_q = {r["question_id"]: r for r in hybrid_results}
        ablated_by_q = {r["question_id"]: r for r in ablated_results}

        hit1_d = hit3_d = hit5_d = hit10_d = mrr_d = 0.0
        count = 0

        for qid in hybrid_by_q:
            if qid not in ablated_by_q:
                continue

            q = questions[qid]
            expect = q["expect"]

            h_hits = hybrid_by_q[qid]["hits"]
            a_hits = ablated_by_q[qid]["hits"]

            hit1_d += hit_at_k(h_hits, expect, 1) - hit_at_k(a_hits, expect, 1)
            hit3_d += hit_at_k(h_hits, expect, 3) - hit_at_k(a_hits, expect, 3)
            hit5_d += hit_at_k(h_hits, expect, 5) - hit_at_k(a_hits, expect, 5)
            hit10_d += hit_at_k(h_hits, expect, 10) - hit_at_k(a_hits, expect, 10)
            mrr_d += mrr_at_k(h_hits, expect, 10) - mrr_at_k(a_hits, expect, 10)
            count += 1

        if count > 0:
            print(
                f"| {ablated} | {hit1_d / count:+.2f} | {hit3_d / count:+.2f} | "
                f"{hit5_d / count:+.2f} | {hit10_d / count:+.2f} | {mrr_d / count:+.3f} |"
            )

    print()

    # RRF k analysis
    print("## RRF k Variants")
    print()
    print("| Config | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |")
    print("|" + "|".join(["---"] * 6) + "|")

    for k in [20, 60, 200]:
        config_name = f"hybrid-rrf_k_{k}"
        config_results = by_config.get(config_name, [])
        if not config_results:
            continue

        hit1 = hit3 = hit5 = hit10 = 0
        mrr_sum = 0.0
        total = len(config_results)

        for r in config_results:
            q = questions[r["question_id"]]
            expect = q["expect"]
            hits = r["hits"]

            if hit_at_k(hits, expect, 1):
                hit1 += 1
            if hit_at_k(hits, expect, 3):
                hit3 += 1
            if hit_at_k(hits, expect, 5):
                hit5 += 1
            if hit_at_k(hits, expect, 10):
                hit10 += 1
            mrr_sum += mrr_at_k(hits, expect, 10)

        print(
            f"| {config_name} | {hit1 / total:.2f} | {hit3 / total:.2f} | "
            f"{hit5 / total:.2f} | {hit10 / total:.2f} | {mrr_sum / total:.3f} |"
        )

    print()


if __name__ == "__main__":
    main()
