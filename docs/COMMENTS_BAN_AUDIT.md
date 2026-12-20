# Inline Comment Ban Audit

## Policy (see AGENTS.md)

Inline comments are banned. Only docstrings (Python `"""..."""`) and JSDoc
blocks (TypeScript `/** ... */`) are permitted as code documentation.

Two exceptions:

1. **Config files** (`.toml`, `.ini`, `.cfg`, `.json`) may contain comments for
   human readability.
2. **`# NOTE: <message> [<reference>]` / `// NOTE: <message> [<reference>]`**
   are allowed when `reference` is a valid URL, `docs/...` path, or GitHub
   issue/PR reference.

Tool directives (`# pragma:`, `# type: ignore`) and section separators
(lines of `#` / `//` and dashes only) are also permitted.

## Enforcement

- Python: `scripts/check_inline_comments.py` (runs in `make check`)
- TypeScript: `scripts/check_inline_comments_ts.mjs` (runs in `make check`)

## Audit Findings

### engine/src/kibble_engine/embedders/config.py

| Line | Comment | Disposition |
|------|---------|-------------|
| 26 | `# field name -> kind. "?" means optional (None / empty string -> None).` | **Fix**: Move to field docstring or module docstring |
| 58 | `# self-throttle to stay under a hosted quota` | **Fix**: Move to field docstring |
| 61 | `# first request to a local server may load the model` | **Fix**: Move to field docstring |
| 64 | `# ask the server to truncate vectors (if it supports it)` | **Fix**: Move to field docstring |
| 65 | `# keep the first N dims client-side, then re-normalise` | **Fix**: Move to field docstring |
| 66 | `# e.g. "search_document: " for models that need it` | **Fix**: Move to field docstring |
| 67 | `# e.g. "search_query: "` | **Fix**: Move to field docstring |
| 69 | `# path to a CA bundle for LAN servers with private CAs` | **Fix**: Move to field docstring |
| 162 | `# pragma: no cover` | **Exempt**: Tool directive |

### engine/src/kibble_engine/embedders/openai_compatible.py

| Line | Comment | Disposition |
|------|---------|-------------|
| 58 | `# 408/524: timeouts; 529: "provider overloaded" (all documented by OpenRouter).` | **Fix**: Move to module docstring or constant docstring |
| 125, 164, 247 | Section separators (`# -------------------------------------------------------------`) | **Exempt**: Section separator |
| 334 | `# pragma: no cover` | **Exempt**: Tool directive |
| 364 | `# jitter, so parallel workers spread out` | **Fix**: Move to docstring or remove |
| 469 | `# HTTP-date form: fall back to our own backoff` | **Fix**: Move to docstring or remove |

### engine/src/kibble_engine/embedders/doctor.py

| Line | Comment | Disposition |
|------|---------|-------------|
| 20 | `# Model families whose cards recommend asymmetric prefixes. Checked by substring.` | **Fix**: Move to module docstring or constant docstring |
| 32-33 | Multi-line comment about smoke test purpose | **Fix**: Move to function docstring |

### engine/src/kibble_engine/embedders/canary.py

| Line | Comment | Disposition |
|------|---------|-------------|
| 22-23 | Multi-line comment about BF16 precision and quantization | **Fix**: Move to module docstring or constant docstring |
| 36 | `# cosine to the recorded canary; None when just recorded` | **Fix**: Move to field docstring |
| 59 | `# info is available once a response was seen` | **Fix**: Move to docstring or remove |

### engine/src/kibble_engine/embedders/base.py

| Line | Comment | Disposition |
|------|---------|-------------|
| 53 | `# informational only (never part of the id)` | **Fix**: Move to field docstring |
| 78 | `# (embedded so far, total)` | **Fix**: Move to type alias docstring or remove |

### engine/src/kibble_engine/cli.py

| Line | Comment | Disposition |
|------|---------|-------------|
| 44-45 | Multi-line comment about handshake line and stderr | **Fix**: Move to function docstring |
| 55, 87, 156, 220, 259 | Section separators | **Exempt**: Section separator |

### engine/src/kibble_engine/api/app.py

| Line | Comment | Disposition |
|------|---------|-------------|
| 93 | `# repo_root -> (session, last_used)` | **Fix**: Move to type alias docstring or variable docstring |
| 95 | `# 5 minutes` | **Fix**: Move to constant docstring or remove |
| 101 | `# Clean expired` | **Fix**: Move to inline code block comment (refactor into helper) |
| 113 | `# Create new session` | **Fix**: Move to inline code block comment (refactor into helper) |
| 129 | `# Pydantic models for API` | **Fix**: Convert to module docstring section or remove |
| 215 | `# Shared state` | **Fix**: Convert to variable docstring or remove |
| 235 | `# type: ignore` | **Exempt**: Tool directive |
| 294 | `# Ensure repo_root is absolute and resolved` | **Fix**: Move to inline code block comment or remove |

### engine/src/kibble_engine/store/models.py

| Line | Comment | Disposition |
|------|---------|-------------|
| 68 | `# unix seconds; lets the sweep spot "racy" timestamps` | **Fix**: Move to field docstring |
| 89 | `# the file's labels: 'test', 'vendor', 'generated' (space-separated)` | **Fix**: Move to field docstring |

### engine/src/kibble_engine/store/sqlite/store.py

| Line | Comment | Disposition |
|------|---------|-------------|
| 51 | `# stay well under SQLite's bound-variable limit` | **Fix**: Move to constant docstring |
| 148-607 | Section separators | **Exempt**: Section separator |
| 171 | `# per-connection, not persistent` | **Fix**: Move to inline code comment or remove |
| 222-223 | Multi-line comment about Python-mode writes | **Fix**: Move to method docstring |
| 311-312 | Multi-line comment about validate and pack | **Fix**: Move to method docstring |
| 364-365 | Multi-line comment about cascades | **Fix**: Move to method docstring |
| 496 | `# Unit vectors: L2 distance d relates to cosine as cos = 1 - d^2 / 2.` | **Fix**: Move to inline code comment or remove |
| 517 | `# Weights follow column order: symbol_terms counts 5x the body text.` | **Fix**: Move to inline code comment or remove |
| 523 | `# FTS5's bm25() is lower-is-better (negative); flip so higher is better.` | **Fix**: Move to inline code comment or remove |

### engine/src/kibble_engine/parsing/chunker.py

| Line | Comment | Disposition |
|------|---------|-------------|
| 43 | `# Kinds that become graph symbols (variables and properties are searchable but not nodes).` | **Fix**: Move to constant docstring |
| 86, 124, 144, 264, 346, 385, 463 | Section separators | **Exempt**: Section separator |
| 128 | `# lazy: keeps the chunking logic importable without it` | **Fix**: Move to function docstring |
| 274-275 | `# first part keeps leading comments` / `# last part keeps the wrapper's tail` | **Fix**: Move to inline code comment or remove |
| 401 | `# drop leading blank lines` | **Fix**: Move to inline code comment or remove |
| 405 | `# keep the first line's indentation` | **Fix**: Move to inline code comment or remove |

### engine/src/kibble_engine/parsing/languages.py

| Line | Comment | Disposition |
|------|---------|-------------|
| 28 | `# function \| class \| interface \| type \| enum \| method \| property \| variable` | **Fix**: Move to field docstring |
| 37 | `# returns a tree_sitter.Language` | **Fix**: Move to field docstring |
| 53-109 | Section separators | **Exempt**: Section separator |
| 72 | `# Reached via \`export default function () {}\` and similar.` | **Fix**: Move to inline code comment or remove |
| 88 | `# destructuring etc.` | **Fix**: Move to inline code comment or remove |

### engine/src/kibble_engine/core/*.py

No inline comments found (core modules use docstrings properly).

### mcp/src/ (TypeScript)

| File | Comment Pattern | Disposition |
|------|-----------------|-------------|
| client.ts | `// default 10, 1-50` etc. on type fields | **Fix**: Move to JSDoc `@default` tags |
| client.ts | Section separators (`// ============================================================================`) | **Exempt**: Section separator |
| client.ts | `// Health`, `// Search`, `// Index`, `// Validate request`, `// Helper: create client from engine URL` | **Fix**: Move to JSDoc or remove |
| server.ts | Section separators | **Exempt**: Section separator |
| server.ts | `// Start polling for completion`, `// For now, just call index_list...`, `// A proper /status endpoint would be better...` | **Fix**: Move to JSDoc or remove |
| server.ts | `// Resolve any waiting promises`, `// Continue polling`, `// Ignore errors, keep polling` | **Fix**: Move to JSDoc or remove |
| server.ts | `// Spawn engine`, `// Create client` | **Fix**: Move to JSDoc or remove |
| index.ts | `// Parse command line arguments`, `// Resolve repo to absolute path`, `// Handle shutdown signals`, `// Filter out undefined values from process.env` | **Fix**: Move to JSDoc or remove |
| launcher.ts | `// Use a simpler approach...`, `// Use \`any\` to bypass type issues...`, `// Generate session token and pick port`, `// Build engine command`, `// Prepare environment`, `// Ensure repo is set...`, `// Spawn child process`, `// Capture stdout...`, `// Read stdout for handshake`, `// Parse handshake...`, `// Ignore parse errors...` | **Fix**: Move to JSDoc or remove |
| launcher.ts | `// we handle auth via token` | **Fix**: Move to JSDoc or remove |

### Config files (exempt by policy)

- `engine/pyproject.toml` — TOML config, exempt
- `mcp/package.json` — JSON config (comments not native), exempt
- `.kibble/*.toml` — TOML config, exempt

## Summary

- **Python files**: ~45 inline comments to fix across 10 files
- **TypeScript files**: ~30 inline comments to fix across 5 files
- **Exempt**: Section separators, tool directives (`# pragma:`, `# type: ignore`)
- **Config files**: Not applicable (no `.py` config files)

## Fix Strategy

1. Convert field/type comments to docstrings or JSDoc `@field`/`@default` tags
2. Convert full-line explanatory comments to function/method docstrings
3. Remove redundant comments that explain obvious code
4. Add `NOTE:` references where a comment references external documentation
5. Refactor complex code blocks into helper functions with docstrings instead of inline comments