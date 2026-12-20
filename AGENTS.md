# AGENTS.md

Instructions for coding agents (and humans) working in this repo. Keep this short;
details live in `docs/` and `docs/decisions/`.

## What this is

Kibble: codebase intelligence for coding agents. A TypeScript MCP server
(`mcp/`, npm `@kibble-ai/mcp`) launches a Python engine (`engine/`, PyPI
`kibble-engine`) that talks HTTP on localhost. `eval/` measures retrieval quality.

## Commands

```bash
make setup      # uv sync + npm install
make check      # lint, typecheck, version + OpenAPI drift, all tests (what CI runs)
make test       # tests only
make openapi    # regenerate openapi.json after changing the HTTP API
```

## Architecture rules (do not break without an ADR)

1. `engine/src/kibble_engine/core/` never imports FastAPI or web code. The API
   layer is a thin wrapper; the CLI and eval call `core` directly.
2. All writes for a file go through one transaction (`Store.replace_file`):
   manifest, chunks, FTS rows, vectors, symbols, edges. No partial updates.
3. Freshness is guaranteed at query time (stat sweep of the manifest plus new-file
   and delete detection). Watchers, hooks and idle refresh are optimizations only.
4. Tool responses carry freshness metadata; never silently serve stale data.
5. The engine binds to 127.0.0.1 and requires the per-session bearer token.
6. Secrets come from environment variables only. Never log request bodies or headers.
7. stdout of the engine carries one handshake line at most; logs go to stderr.
8. Tests never touch the network. Embedding tests use the fake OpenAI-compatible server.
9. Retrieval depends on `store.base.Store`, not on SQLite directly.
10. `openapi.json` is committed; the TS client is generated from it.

## Conventions

- Python 3.11+, ruff, pyright. TypeScript strict, ESM (`.js` extensions in imports).
- Versions of `kibble-engine` and `@kibble-ai/mcp` move in lockstep (`make check-versions`).
  - Python (`kibble-engine`) uses PEP 440: `1.0.0a0`, `1.0.0b1`, `1.0.0rc1`, `1.0.0`
  - npm/TS (`@kibble-ai/mcp`) uses semver: `1.0.0-alpha`, `1.0.0-beta.1`, `1.0.0-rc.1`, `1.0.0`
  - `scripts/check_versions.py` compares base X.Y.Z across both schemes.
- New dependency? Say why in the PR; prefer the standard library when it is close.
- Architecture decision? Add a half-page ADR in `docs/decisions/`.

## Version bumps (every session)

Every session summary must include a version-bump line if any user-visible change
was made. Follow semver for the base X.Y.Z:

| Change type | Version part | Example |
|-------------|-------------|---------|
| Breaking API change | Major | `1.0.0` → `2.0.0` |
| New feature | Minor | `1.0.0` → `1.1.0` |
| Bug fix / internal | Patch | `1.0.0` → `1.0.1` |

Python (`kibble-engine`) uses PEP 440; npm/TS (`@kibble-ai/mcp`) uses semver.
They are **different schemes** and do not map 1:1 on prerelease suffixes
(e.g. `1.0.0a2` is not `1.0.0-alpha.2`). Use each scheme's native syntax:

- `engine/pyproject.toml` — PEP 440 (`1.0.0a0`, `1.0.0b1`, `1.0.0rc1`, `1.0.0`)
- `engine/src/kibble_engine/__init__.py` — `__version__` (same as pyproject)
- `mcp/package.json` — semver (`1.0.0-alpha`, `1.0.0-beta.1`, `1.0.0-rc.1`, `1.0.0`)
- `mcp/src/version.ts` — `VERSION` (same as package.json)

Run `make check-versions` after editing. It normalizes to base X.Y.Z across both
schemes, so `1.0.0a0` and `1.0.0-alpha` are considered in lockstep (both `1.0.0`).

## Kibble codebase intelligence

Kibble indexes this repo for fast, fresh code answers. Prefer Kibble over grep/read
when asking about:

- "Where is X defined?" (identifier search)
- "How does Y work?" (natural language search)
- "What calls Z?" (cross-file usage)
- "What changed recently?" (freshness-aware search)

Available tools: `search`, `index`, `index_status`, `index_list`, `status`,
`find_callers`, `get_dependencies`, `impact_of_change`.

## Definition of done

`make check` passes, behavior is covered by a test, and any user-visible change is in
`CHANGELOG.md`.
