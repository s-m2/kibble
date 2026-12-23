# Changelog

All notable changes are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/) (pre-1.0: anything may change).

## [Unreleased]

### Added
- Repository scaffold: Python engine, TypeScript MCP shim, eval harness, ADRs.
- SQLite store: `replace_file` atomic over chunks/FTS/vectors/graph, vec0 + pure-Python backends
- tree-sitter chunker (TS/JS/TSX/Python + text fallback), enriched embed text, symbol extraction
- OpenAI-compatible embedder with retries, pacing, `doctor`, drift canary, `slice_dimensions`
- Scanner (git-aware), stat sweep (racy-timestamp safe), windowed batched indexer, `Refresher`, `Session`
- CLI: `index`, `status`, `search`, `doctor`, `serve`, `version`
- Hybrid search: weighted RRF fusion, query-shape weighting, identifier expansion, tag weights, diversity, degradation mode
- HTTP API: `/health`, `/search` (POST), `/index` (POST job model), `/index/{job_id}` (GET status), `/index` (GET list)
- Eval harness: `eval/run.py`, `eval/analyze.py`, 35 questions for api-server, results in `docs/eval-results.md`
- Graph extraction (ADR 0014): module-level anonymous callback & registration call-site symbols (`__anon_*` formatted as `<label>@<file>:<line>` in traversal results), callback/middleware `references` edges, file-level `imports` edge attribution (`import`/`from`/`require`) for `get_dependencies`, and factory-returned inner function extraction (`authenticateToken`, `isRevoked`)
- Scoped edge resolution: `SqliteStore.resolve_edges` scopes by same-file first then language family (`js_ts` vs `python`), `Store.get_incoming_edges` scopes by `target_id` and ranks non-test callers before tests, and `core/graph.py` keys `visited` by `(id, name)` and skips `depth >= 1` expansion on unresolved leaf stubs
- Python + TS graph eval set (`eval/questions/kibble.toml`) and `--repo-path` support in `eval/run.py`
- MCP server: `search`, `index`, `index_status`, `index_list`, `status` tools; launcher with free port, session token, health polling, orphan-safe cleanup; TypeScript client from `openapi.json`
- Versioning: PEP 440 for Python (`kibble-engine`), semver for npm (`@kibble-ai/mcp`), lockstep enforced by `check_versions.py`
- CI publishing: release workflow for PyPI (OIDC) and npm (provenance) on push to main

### Fixed
- `mcp/src/launcher.ts`: parse engine listening handshake as JSON instead of matching `"event":"listening"` without spaces (which hung startup indefinitely), fail fast if the engine exits before the handshake, and remove `--no-auth` so per-session bearer token authentication is enforced.
- `mcp/src/client.ts`: include FastAPI `detail` text in `KibbleApiError` messages.
- `engine/src/kibble_engine/core/graph.py`: make `impact_of_change` traverse both incoming callers/dependents and outgoing dependencies without cross-bouncing; fix `find_callers` edge direction to point from caller to callee, restrict `find_callers` to `calls`/`references` edges via `Store.get_incoming_edges`, and format synthetic `__anon_*` labels for display.
- `eval/run.py`: consolidate redundant graph config variants into a single `graph` config dispatched by question kind.
- `engine/src/kibble_engine/parsing/chunker.py` & `languages.py`: pass unwrapped syntax nodes to `spec.edges` (`export ...`, `@decorator`), support TS/JS `lexical_declaration` / `variable_declaration` / class field arrow functions, `member_expression` calls, and TS `extends_clause` / `implements_clause` inheritance; fix Python `call` (`function`), `attribute` (`attribute`), and `class_definition` (`superclasses`) tree-sitter field names; attribute nested inline callbacks (`arrow_function`, `function_expression`, `lambda`) inside named definitions to the enclosing named symbol.

### Changed
- Default RRF k: 60 → 20 (eval validated)
- Default tag_weights: enabled → disabled (eval validated neutral/negative)
- Default shape_weighting: enabled → disabled (eval validated neutral/negative)

### Docs
- `docs/eval-results.md`: full eval report with metrics, ablation analysis, RRF k variants
- `docs/mcp-client.md`: per-project OpenCode MCP setup guide with AGENTS.md snippet
- `AGENTS.md`: versioning policy (PEP 440 vs semver), version bump instructions
