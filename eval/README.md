# eval

The harness that decides which retrieval choices actually earn their place.
It calls `kibble_engine.core` directly (no server needed).

Completed grid (against `api-server` @ `8ae04c353f80`, Ollama `nomic-embed-text` 768):

- vector-only vs BM25-only vs fused (RRF) — hybrid wins on all metrics
- ablation: `shape_weighting`, `drop_stopwords`, `expand_identifiers`, tag weights,
  `max_per_file`, `collapse_overlaps` — tag_weights and shape_weighting neutral/negative
- RRF k variants: 20 beats 60 and 200 (changed default from 60 → 20)
- freshness: edit→query, new-file→query, delete→query all pass
- distractor volume: hybrid degrades least (-5pp vs vector -8pp vs keyword -3pp)

Results: `docs/eval-results.md`.

`questions/` holds question sets with expected answers (stdlib `tomllib`). Real repos
are fetched into `eval/.repos/` (gitignored); never vendored. Current question set:
`api-server.toml` (35 questions: 12 natural, 6 identifier, 6 usage, 6 cross-file, 5 config).

Runner: `eval/run.py --repo <name> --config <toml> --questions <toml> --out <json>`.
Analyzer: `eval/analyze.py <json> <toml>`.
