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
| SQLite store: `replace_file` atomic over chunks/FTS/vectors/graph, vec0 + pure-Python backends | done, verified |
| tree-sitter chunker (TS/JS/TSX/Python + text fallback), enriched embed text | done, verified |
| OpenAI-compatible embedder, retries, pacing, `doctor`, drift canary, `slice_dimensions` | done, verified against OpenRouter free `nvidia/nemotron-3.5-embed-1b:free` (doctor 5/5 ok) |
| scanner (git-aware), stat sweep (racy-timestamp safe), windowed batched indexer, `Refresher`, `Session`, CLI `index/status/search/doctor`, `.env` support | done, verified |
| hybrid search (`core/search.py`, weighted RRF, filters, tag weights, diversity, degradation) | done, verified; defaults: rrf_k=20, tag_weights off, shape_weighting off |
| eval harness (`eval/run.py`, `eval/analyze.py`, 35 questions for api-server) | done, verified against api-server @ 8ae04c35 |
| FastAPI endpoints (`/search`, `/index` job model, `/index/{job_id}`, `/index` list) | done, verified |
| TS MCP server/launcher (`search`, `index`, `index_status`, `index_list`, `status` tools) | done, typechecked, built |
| Graph edges (symbols stored, no call edges yet) | NOT built (PoC 2) |
| Watcher/hooks, reranker, relevance floor | NOT built |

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
- OpenRouter profile: `base_url=https://openrouter.ai/api/v1`, `model=nvidia/nemotron-3.5-embed-1b:free`
  (the `nemotron-3-embed-1b:free` model is no longer available; check OpenRouter for current models),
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

## Next task: MCP server integration testing

The MCP server (`@kibble-ai/mcp`) is implemented with tools (`search`, `index`, `index_status`,
`index_list`, `status`), launcher (free port, session token, health polling, orphan-safe cleanup),
and TypeScript client (from `openapi.json`). Next: test end-to-end with a coding agent (OpenCode,
Claude Code, Cursor) on a real project.

See `docs/mcp-client.md` for per-project OpenCode setup instructions.

## After MCP: PoC 2 (graph)

- Symbols and edges per file inside `replace_file`
- Resolution pass; traversal limits and truncation flags
- `find_callers`, `get_dependencies`, `impact_of_change`
- Hybrid vector + graph retrieval in the eval

## Eval harness (already built)

`eval/run.py` and `eval/analyze.py` are implemented. 35 questions for `api-server`
(@ `8ae04c353f80`) in `eval/questions/api-server.toml`. Results in `docs/eval-results.md`.
Target repo was changed from `web-ui` to `api-server` (git@gitlab.com:reburner/api-server.git).
