#!/usr/bin/env python3
"""Eval entry point for Kibble retrieval evaluation.

Usage:
    eval/run.py --repo api-server --config .kibble/ollama.toml
    --questions eval/questions/api-server.toml
    --out eval/results/api-server-ollama.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# Add engine to path
sys.path.insert(0, str(Path(__file__).parent.parent / "engine" / "src"))

from kibble_engine.core.graph import find_callers, get_dependencies, impact_of_change
from kibble_engine.core.search import SearchConfig
from kibble_engine.core.session import open_session


@dataclass
class Question:
    id: str
    kind: str
    query: str
    expect: list[str]
    note: str = ""


@dataclass
class EvalResult:
    question_id: str
    query: str
    kind: str
    config_name: str
    config: dict[str, Any]
    hits: list[dict[str, Any]]
    timings_ms: dict[str, float]
    degraded: list[str]
    weights: tuple[float, float]
    query_shape: str
    keyword_query: str


@dataclass
class EvalRun:
    repo: str
    sha: str
    embedder_id: str
    embed_dim: int
    results: list[EvalResult]


def load_questions(path: Path) -> tuple[str, str, list[Question]]:
    with path.open("rb") as f:
        data = tomllib.load(f)
    repo = data["repo"]
    sha = data["sha"]
    questions = [Question(**q) for q in data["question"]]
    return repo, sha, questions


def make_configs() -> list[tuple[str, SearchConfig]]:
    """Ablation grid: base configs + each switch off + rrf_k variants."""
    configs = []

    # Base configs
    configs.append(("vector", SearchConfig(mode="vector")))
    configs.append(("keyword", SearchConfig(mode="keyword")))
    configs.append(("hybrid", SearchConfig(mode="hybrid")))

    # Hybrid minus each switch
    configs.append(
        ("hybrid-no_shape_weighting", SearchConfig(mode="hybrid", shape_weighting=False))
    )
    configs.append(("hybrid-no_drop_stopwords", SearchConfig(mode="hybrid", drop_stopwords=False)))
    configs.append(
        ("hybrid-no_expand_identifiers", SearchConfig(mode="hybrid", expand_identifiers=False))
    )
    configs.append(("hybrid-no_tag_weights", SearchConfig(mode="hybrid", tag_weights={})))
    configs.append(("hybrid-no_max_per_file", SearchConfig(mode="hybrid", max_per_file=100)))
    configs.append(
        ("hybrid-no_collapse_overlaps", SearchConfig(mode="hybrid", collapse_overlaps=False))
    )

    # RRF k variants
    for k in (20, 60, 200):
        configs.append((f"hybrid-rrf_k_{k}", SearchConfig(mode="hybrid", rrf_k=k)))

    # Graph retrieval configs
    configs.append(("graph-callers", SearchConfig(mode="graph", max_depth=3, max_nodes=100)))
    configs.append(("graph-dependencies", SearchConfig(mode="graph", max_depth=3, max_nodes=100)))
    configs.append(("graph-impact", SearchConfig(mode="graph", max_depth=3, max_nodes=100)))

    return configs


def run_eval(
    repo_path: Path,
    config_path: Path,
    questions: list[Question],
    configs: list[tuple[str, SearchConfig]],
) -> list[EvalResult]:
    """Run all questions against all configs."""
    print(f"Opening session for {repo_path}...")
    session = open_session(repo_path, config_path=config_path)
    with session:
        searcher = session.searcher

        # Ensure index is fresh once
        print("Ensuring index is fresh...")
        refresh_report = session.refresher.refresh()
        refreshed = len(refresh_report.refreshed)
        removed = len(refresh_report.removed)
        print(f"  Refreshed {refreshed} files, {removed} removed")

        results = []
        for q in questions:
            print(f"\nQuery {q.id} ({q.kind}): {q.query[:60]}...")
            for config_name, config in configs:
                is_graph = config.mode == "graph"
                is_graph_question = q.kind in ("caller", "dependency", "impact")
                if is_graph != is_graph_question:
                    continue

                if is_graph:
                    if q.kind == "caller":
                        result = find_callers(
                            session.store,
                            q.query,
                            max_depth=config.max_depth,
                            max_nodes=config.max_nodes,
                        )
                    elif q.kind == "dependency":
                        result = get_dependencies(
                            session.store,
                            q.query,
                            max_depth=config.max_depth,
                            max_nodes=config.max_nodes,
                        )
                    elif q.kind == "impact":
                        result = impact_of_change(
                            session.store,
                            q.query,
                            max_depth=config.max_depth,
                            max_nodes=config.max_nodes,
                        )
                    else:
                        raise ValueError(
                            f"Unknown graph question kind: {q.kind} "
                            f"(expected caller/dependency/impact)"
                        )

                    hit_dicts = [
                        {
                            "path": n.symbol.file_path,
                            "symbol": n.symbol.name,
                            "kind": n.symbol.kind,
                            "depth": n.depth,
                            "via": n.via,
                        }
                        for n in result.nodes
                    ]
                    timings_ms = {}
                    degraded = []
                    weights = (1.0, 1.0)
                    query_shape = "graph"
                    keyword_query = ""

                    results.append(
                        EvalResult(
                            question_id=q.id,
                            query=q.query,
                            kind=q.kind,
                            config_name=config_name,
                            config=config.__dict__,
                            hits=hit_dicts,
                            timings_ms=timings_ms,
                            degraded=degraded,
                            weights=weights,
                            query_shape=query_shape,
                            keyword_query=keyword_query,
                        )
                    )

                    top_path = hit_dicts[0]["path"] if hit_dicts else "NONE"
                    print(f"  {config_name:35s} top: {top_path}  (hits: {len(hit_dicts)})")
                else:
                    response = searcher.search(q.query, config=config, fresh=False)

                    hit_dicts = [h.to_dict() for h in response.hits]

                    results.append(
                        EvalResult(
                            question_id=q.id,
                            query=q.query,
                            kind=q.kind,
                            config_name=config_name,
                            config=config.__dict__,
                            hits=hit_dicts,
                            timings_ms=response.timings_ms,
                            degraded=response.degraded,
                            weights=response.weights,
                            query_shape=response.shape,
                            keyword_query=response.keyword_query,
                        )
                    )

                    top_path = hit_dicts[0]["path"] if hit_dicts else "NONE"
                    total_ms = response.timings_ms.get("total", 0)
                    print(
                        f"  {config_name:35s} top: {top_path}  "
                        f"(hits: {len(hit_dicts)}, total_ms: {total_ms:.1f})"
                    )

        return results


def main():
    parser = argparse.ArgumentParser(description="Kibble retrieval evaluation runner")
    parser.add_argument("--repo", required=True, help="Repo name under eval/.repos/")
    parser.add_argument("--config", required=True, help="Embedder config TOML path")
    parser.add_argument("--questions", required=True, help="Questions TOML path")
    parser.add_argument("--out", required=True, help="Output JSON path")
    args = parser.parse_args()

    repo_root = Path(__file__).parent / ".repos" / args.repo
    config_path = Path(args.config)
    questions_path = Path(args.questions)
    out_path = Path(args.out)

    if not repo_root.exists():
        print(f"Repo not found: {repo_root}", file=sys.stderr)
        sys.exit(1)

    repo_name, sha, questions = load_questions(questions_path)
    print(f"Loaded {len(questions)} questions for {repo_name} @ {sha[:12]}")

    configs = make_configs()
    total_searches = sum(
        1
        for q in questions
        for _, c in configs
        if (c.mode == "graph") == (q.kind in ("caller", "dependency", "impact"))
    )
    print(
        f"Running {len(configs)} config variants × {len(questions)} "
        f"questions = {total_searches} searches"
    )

    start = time.time()
    results = run_eval(repo_root, config_path, questions, configs)
    elapsed = time.time() - start

    # Build output
    session = open_session(repo_root, config_path=config_path)
    with session:
        embedder_id = session.embedder.info.embedder_id
        embed_dim = session.embedder.info.dim

    run = EvalRun(
        repo=repo_name,
        sha=sha,
        embedder_id=embedder_id,
        embed_dim=embed_dim,
        results=results,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w") as f:
        json.dump(asdict(run), f, indent=2)

    print(f"\nDone in {elapsed:.1f}s. Results written to {out_path}")
    print(f"Total searches: {len(results)}")


if __name__ == "__main__":
    main()
