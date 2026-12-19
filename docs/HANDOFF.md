# Kibble handoff (2026-11-23)

Paste this whole file as the first message of a new chat, then add ONE task. Keep turns small:
one task per message, and avoid "continue" chains.

## What Kibble is
Codebase intelligence for coding agents. Python engine (`engine/`, PyPI `kibble-engine`) indexes a
repo (tree-sitter chunks, SQLite + sqlite-vec + FTS5), hybrid search (vector + BM25 fused by RRF),
freshness guaranteed at query time. TypeScript MCP shim (`mcp/`, npm `@kibble-ai/mcp`) will front it.
Repo: github.com/s-m2/kibble, monorepo (`engine/`, `mcp/`, `eval/`, `docs/`), Apache-2.0, npm + uv + make.
Read `AGENTS.md` (architecture rules) and `docs/decisions/0001-0012` before changing design.

## Status
| Piece | State |
|---|---|
| SQLite store: `replace_file` atomic over chunks/FTS/vectors/graph, vec0 + pure-Python backends | done, verified on my machine |
| tree-sitter chunker (TS/JS/TSX/Python + text fallback), enriched embed text | done, verified |
| OpenAI-compatible embedder, retries, pacing, `doctor`, drift canary, `slice_dimensions` | done, verified against OpenRouter free `nvidia/nemotron-3-embed-1b:free` (doctor 5/5 ok) |
| scanner (git-aware), stat sweep (racy-timestamp safe), windowed batched indexer, `Refresher`, `Session`, CLI `index/status/search/doctor`, `.env` support | done; needs `kibble-pyright-fix.zip` (Mapping params) |
| hybrid search (`core/search.py`, weighted RRF, filters, tag weights, diversity, degradation) | patch delivered (`kibble-hybrid-search-patch.zip`), NOT yet applied or run by me |
| eval harness | NOT built (next) |
| FastAPI endpoints beyond `/health`, TS MCP server/launcher, graph edges (symbols stored, no call edges yet), watcher/hooks, reranker, relevance floor | NOT built |

## Commands
```bash
make setup && make check                      # lint, pyright, drift checks, all tests
uv run ruff check --fix . && uv run ruff format .   # run after applying any patch zip
uv run kibble-engine doctor --config .kibble/openrouter.toml
uv run kibble-engine index  --repo PATH --config .kibble/openrouter.toml
uv run kibble-engine search "query" --repo PATH [--mode vector|keyword] [--json]
uv run kibble-engine status --repo PATH
```

## Config and constraints
- OpenRouter profile: `base_url=https://openrouter.ai/api/v1`, `model=nvidia/nemotron-3-embed-1b:free`,
  `api_key_env=OPENROUTER_API_KEY` (in `.env`, read automatically), `doc_prefix="passage: "`,
  `query_prefix="query: "`, `batch_size=64`, `concurrency=1`, `requests_per_minute=15`.
- Free tier: 20 req/min, 50 req/day (1000 with $10 credit). `doctor` costs ~7 requests.
- **Free endpoint logs data: only index open-source repos with it.** Private code: local Ollama
  `nomic-embed-text` (`search_document: ` / `search_query: ` prefixes, 768 dims).
- Never paste secrets. Config files hold no keys.

## Working agreement
- The assistant's sandbox has NO network and cannot run ruff/pyright/pytest/uv/sqlite-vec/tree-sitter
  for real; it tests with stand-ins. I run `make check` and paste failures. Deliveries are zips
  of repo-relative files to unzip over the repo.
- Lessons: use `Mapping` (not `dict`) for read-only parameters (pyright invariance); every test must
  be shown to fail under a deliberate mutation; defaults that are guesses must have an ablation switch.

## Next task: eval harness (`eval/`)
Target repo: https://gitlab.com/reburner/web-ui (AGPLv3, open source). Clone to `eval/.repos/web-ui`
(gitignored), pin the commit SHA in the question file. Never vendor it into this repo.

**Question file** `eval/questions/web-ui.toml` (stdlib `tomllib`, no new dependency):
```toml
repo = "web-ui"
sha  = "<full commit sha>"

[[question]]
id     = "q001"
kind   = "natural"                 # natural | identifier | usage | cross-file | config
query  = "where is the websocket reconnect logic?"
expect = ["src/net/socket.ts"]     # ANY of these paths counts as a hit
lines  = ""                        # optional "path:start-end" the hit must overlap
note   = "why this is the answer"
```
**Metrics**: hit@1/3/5/10, MRR@10, per-kind breakdown, latency (p50/p95 from `timings_ms`).
**Runner** `eval/run.py --repo ... --config ... --questions ... --out eval/results/<label>.json`:
index once (the embedding cache makes reruns free), then query with `fresh=False`.
**Grid**: vector | keyword | hybrid | hybrid minus each of: `shape_weighting`, `drop_stopwords`,
`expand_identifiers`, tag weights, `max_per_file`, `collapse_overlaps`; plus `rrf_k` in {20, 60, 200}.
**Freshness cases** (on a temp copy): edit then query immediately; new file then query immediately;
delete then query; each must pass with all idle/watch triggers off.
**Distractor test**: same questions with extra unrelated repos added to the same index; plot recall
vs distractor volume for vector / keyword / hybrid.
**Report**: markdown table into `docs/eval-results.md` with embedder config, SHA, date.
Later grid: embedder choice (nomic 768 vs nemotron-1B 2048 vs sliced 1024).

## Prompt for a local coding agent: author the questions (paste this to it)
> Read the repository at `eval/.repos/web-ui` (record `git rev-parse HEAD`). Write 35 retrieval
> questions in `eval/questions/web-ui.toml` using the format above. Mix: 12 `natural` (paraphrases
> that do NOT reuse the code's own words), 6 `identifier` (exact function/class/constant names),
> 6 `usage` ("what calls / where is X used"), 6 `cross-file` (answer spans 2+ files; list all
> acceptable paths), 5 `config`/build/tooling. For every question verify with grep that each
> `expect` path exists and really contains the answer. Prefer questions an engineer would actually
> ask. Avoid answers that are just a filename. Do not run or consult Kibble while writing (avoids
> bias). Add a one-line `note` per question. Report any question you were unsure about.

## What to attach to the new chat
Only: this file, `engine/src/kibble_engine/core/search.py`, `core/session.py`, `cli.py`, and the
finished `web-ui.toml`. Not the whole repo.
