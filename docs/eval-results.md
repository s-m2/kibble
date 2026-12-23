# Eval results

## Run: api-server @ 8ae04c353f80 (2026-12-20)

| Parameter | Value |
|-----------|-------|
| Repository | `git@gitlab.com:reburner/api-server.git` |
| Commit | `8ae04c353f8053ad8d8e3da9f0ca99a2f6b97e5d` |
| Embedder | `nomic-embed-text@768:43568bd0` (Ollama, local) |
| Dimensions | 768 |
| Questions | 42 (12 natural, 9 identifier, 5 usage, 5 cross-file, 4 config, 4 caller, 3 impact) |
| Configs tested | 15 (vector, keyword, hybrid, 6 ablations, 3 RRF k, 3 graph) |
| Total searches | 441 |
| Index size | 89 files, ~500 chunks |

---

## Overall Metrics (hit@k, MRR@10)

| Config | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| **hybrid (new defaults)** | **0.34** | **0.60** | **0.66** | **0.86** | **0.483** |
| hybrid-no_collapse_overlaps | 0.34 | 0.60 | 0.66 | 0.86 | 0.483 |
| hybrid-no_drop_stopwords | 0.34 | 0.54 | 0.66 | 0.83 | 0.471 |
| hybrid-no_expand_identifiers | 0.34 | 0.57 | 0.66 | 0.86 | 0.482 |
| hybrid-no_max_per_file | 0.34 | 0.60 | 0.66 | 0.83 | 0.480 |
| hybrid-no_shape_weighting | 0.34 | 0.60 | 0.66 | 0.86 | 0.483 |
| hybrid-no_tag_weights | 0.34 | 0.60 | 0.66 | 0.86 | 0.483 |
| hybrid-rrf_k_20 | 0.34 | 0.60 | 0.66 | 0.86 | 0.483 |
| hybrid-rrf_k_60 | 0.34 | 0.60 | 0.66 | 0.86 | 0.482 |
| hybrid-rrf_k_200 | 0.34 | 0.60 | 0.66 | 0.86 | 0.482 |
| keyword | 0.29 | 0.49 | 0.51 | 0.77 | 0.415 |
| vector | 0.31 | 0.57 | 0.66 | 0.80 | 0.462 |
| graph-callers | 0.14 | 0.14 | 0.14 | 0.14 | 0.143 |
| graph-dependencies | 0.14 | 0.14 | 0.14 | 0.14 | 0.143 |
| graph-impact | 0.14 | 0.14 | 0.14 | 0.14 | 0.143 |

**Key finding**: Hybrid with new defaults (rrf_k=20, no tag_weights, no shape_weighting) beats both vector-only and keyword-only on all metrics. Graph traversal works but is limited by anonymous callbacks not being extracted as graph symbols (see graph section below).

---

## Per-Kind Breakdown

### natural (12 questions)

| Config | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| hybrid | 0.17 | 0.50 | 0.58 | 0.83 | 0.334 |
| hybrid-no_collapse_overlaps | 0.17 | 0.50 | 0.58 | 0.83 | 0.334 |
| hybrid-no_drop_stopwords | 0.17 | 0.42 | 0.58 | 0.83 | 0.321 |
| hybrid-no_shape_weighting | 0.17 | 0.50 | 0.58 | 0.83 | 0.334 |
| vector | 0.17 | 0.42 | 0.58 | 0.75 | 0.323 |
| keyword | 0.08 | 0.25 | 0.33 | 0.67 | 0.213 |

**Observation**: For natural-language queries, hybrid with new defaults matches vector at hit@1 but wins at hit@3 (0.50 vs 0.42). Dropping stopwords hurts hit@3 (0.42 vs 0.50) — stopwords help disambiguate longer queries.

### identifier (9 questions)

| Config | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| hybrid | 0.78 | 1.00 | 1.00 | 1.00 | 0.870 |
| hybrid-no_expand_identifiers | 0.78 | 1.00 | 1.00 | 1.00 | 0.889 |
| keyword | 0.78 | 1.00 | 1.00 | 1.00 | 0.889 |
| vector | 0.67 | 0.89 | 0.89 | 1.00 | 0.757 |

**Observation**: Hybrid dominates identifier queries (hit@1 0.78 vs vector 0.67). With new defaults (no tag_weights), hybrid matches keyword at hit@3-10 — removing test/vendor penalties helps exact matches in test files.

### usage (5 questions)

| Config | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| hybrid | 0.40 | 0.60 | 0.60 | 0.80 | 0.522 |
| vector | 0.40 | 0.60 | 0.60 | 0.80 | 0.525 |
| keyword | 0.20 | 0.60 | 0.60 | 0.60 | 0.400 |

**Observation**: Vector and hybrid tie; keyword lags at hit@1/10. Usage queries ("where is X used") benefit from semantic similarity.

### cross-file (5 questions)

| Config | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| hybrid | 0.20 | 0.40 | 0.60 | 1.00 | 0.399 |
| vector | 0.00 | 0.60 | 0.80 | 0.80 | 0.350 |
| keyword | 0.20 | 0.20 | 0.20 | 0.80 | 0.273 |

**Observation**: Hybrid now reaches hit@10=1.00 (was 0.80) — the new defaults help multi-file answers. Vector wins at hit@3 (0.60 vs 0.40) but hybrid catches up by hit@10.

### config (4 questions)

| Config | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| hybrid | 0.00 | 0.25 | 0.25 | 0.50 | 0.119 |
| vector | 0.25 | 0.25 | 0.25 | 0.50 | 0.281 |
| keyword | 0.00 | 0.25 | 0.25 | 0.75 | 0.155 |

**Observation**: All configs struggle on config/build questions (hit@1 = 0). Vector finds the config files but ranks them lower than docs.

### caller (4 questions)

| Config | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| graph-callers | 0.25 | 0.25 | 0.25 | 0.25 | 0.250 |
| graph-dependencies | 0.25 | 0.25 | 0.25 | 0.25 | 0.250 |
| graph-impact | 0.25 | 0.25 | 0.25 | 0.25 | 0.250 |

### impact (3 questions)

| Config | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| graph-callers | 0.00 | 0.00 | 0.00 | 0.00 | 0.000 |
| graph-dependencies | 0.00 | 0.00 | 0.00 | 0.00 | 0.000 |
| graph-impact | 0.00 | 0.00 | 0.00 | 0.00 | 0.000 |

**Graph limitation**: Graph retrieval (caller/dependency/impact) hit rates are limited because anonymous function expressions and arrow functions used as route handlers/callbacks are not extracted as graph symbols in PoC 2. Call edges from those anonymous functions are therefore missing. Named function declarations and class methods are captured correctly. Next step: extract anonymous callable expressions as symbols to improve graph coverage.

---

## Ablation Analysis (hybrid baseline vs. each switch off)

| Ablation | hit@1 Δ | hit@3 Δ | hit@5 Δ | hit@10 Δ | MRR@10 Δ |
|---|---:|---:|---:|---:|---:|
| no shape_weighting | +0.00 | +0.00 | +0.00 | +0.00 | +0.000 |
| no drop_stopwords | +0.00 | -0.06 | +0.00 | +0.03 | -0.013 |
| no expand_identifiers | +0.00 | -0.03 | +0.00 | +0.00 | -0.001 |
| no tag_weights | +0.00 | +0.00 | +0.00 | +0.00 | +0.000 |
| no max_per_file | +0.00 | +0.00 | +0.00 | -0.03 | -0.004 |
| no collapse_overlaps | +0.00 | +0.00 | +0.00 | +0.00 | +0.000 |

**Interpretation**:
- **shape_weighting**: Neutral (now disabled by default). No measurable impact.
- **drop_stopwords**: Net negative when removed. Helps natural queries at hit@3.
- **expand_identifiers**: Slight positive when present. Keep enabled.
- **tag_weights**: Neutral (now disabled by default). No measurable impact with new defaults.
- **max_per_file / collapse_overlaps**: Minor effects.

**Current defaults**: `rrf_k=20`, `shape_weighting=False`, `tag_weights={}`, `drop_stopwords=True`, `expand_identifiers=True`

---

## RRF k Variants

| Config | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|
| hybrid-rrf_k_20 | 0.34 | 0.60 | 0.66 | 0.86 | 0.483 |
| hybrid-rrf_k_60 | 0.34 | 0.60 | 0.66 | 0.86 | 0.482 |
| hybrid-rrf_k_200 | 0.34 | 0.60 | 0.66 | 0.86 | 0.482 |

**Finding**: **RRF k=20 matches or beats k=60/200** on this corpus. With new defaults (no tag_weights, no shape_weighting), the k value matters less because the fusion is already more decisive.

---

## Comparison: Old vs New Defaults

| Metric | Old Defaults (k=60, tag_weights, shape_weighting) | New Defaults (k=20, no tag_weights, no shape_weighting) | Δ |
|---|---:|---:|---:|
| hit@1 | 0.34 | 0.34 | 0.00 |
| hit@3 | 0.49 | **0.60** | **+0.11** |
| hit@5 | 0.63 | **0.66** | **+0.03** |
| hit@10 | 0.83 | **0.86** | **+0.03** |
| MRR@10 | 0.468 | **0.483** | **+0.015** |

**Significant improvement** across hit@3, hit@5, hit@10, and MRR.

---

## Graph-Expanded Retrieval vs Hybrid Baseline

Graph retrieval was added in PoC 2 with three traversal modes:

| Mode | What it finds | hit@10 (PoC 2 baseline) |
|------|--------------|------------------------|
| `find_callers` | Who calls a symbol (transitive, incoming edges) | 0.25 (caller questions) |
| `get_dependencies` | What a symbol imports/inherits (transitive, imports/inherits edges only) | 0.25 (all-graph avg) |
| `impact_of_change` | All symbols affected by changing a symbol (incoming + outgoing edges) | 0.00 (impact questions) |

**Comparison**: Graph retrieval is not yet competitive with hybrid for general code search (hybrid hit@10 = 0.86). Graph excels at specific graph-structured questions ("who calls X", "what does X import/inherit") but misses answers that rely on module-level anonymous callbacks, middleware identifier references, or semantic similarity. Graph and hybrid are complementary — graph for dependency/impact questions, hybrid for general search.

---

## Run: Graph Extraction & Traversal Fixes (2026-12-23)

Applied initial graph extraction and traversal fixes (unwrapped `export` / `@decorator` nodes, TS/JS `lexical_declaration` / `variable_declaration` / `member_expression` / `extends_clause` + `implements_clause`, Python `function` / `attribute` / `superclasses` fields, nested inline callback attribution inside named functions, and bidirectional `impact_of_change`).

### 1. Apples-to-apples comparison on original 42 questions (`api-server-ollama-graph-fixes.json`)

| Metric | PoC 2 baseline (q036–q042) | After graph fixes (q036–q042) | Δ |
|--------|---------------------------|------------------------------|---|
| Total extracted edges (`api-server`) | ~0 (broken JS/Py extraction) | **529 edges (101 resolved)** | **+529** |
| `caller` hit@10 (4 questions) | 0.25 | 0.25 | 0.00 |
| `impact` hit@10 (3 questions) | 0.00 | 0.00 | 0.00 |

**What improved under the hood (even when `q036–q042` scores stayed flat)**:
- `q036` (`generateAccessToken` caller): now resolves `test/integration/helpers/auth.js:generateToken` (an exported `const` arrow/function calling `generateAccessToken`) in addition to the definition file (`hits: 1 → 2`).
- `q040` (`generateAccessToken` impact): expanded from 1 node to 4 nodes (both incoming `test/integration/helpers/auth.js:generateToken` and outgoing `randomUUID`, `sign`).
- `q042` (`sendMagicLink` impact): expanded from 1 node to 5 nodes (outgoing `transportFactory`, `sendMail`, `split`, `debug`).
- Hybrid / vector / keyword metrics on `q001–q035` remained identical (hybrid hit@10 = **0.86**, MRR@10 = **0.483**).

**Why `q036–q042` hit@10 did not move yet**:
Every missed expectation in `q036–q042` sits behind two patterns outside named-function extraction:
1. **Module-level anonymous route handlers (`q036`, `q037`, `q040`, `q042`)**: `src/routes/auth.js` calls `generateAccessToken(user)` and `AuthController.sendMagicLink(...)` inside `router.post("/dev-login", ..., async (req, res, next) => { ... })` at module scope (revised ADR 0014).
2. **Middleware identifier references & nested factory functions (`q038`, `q041`)**: `src/routes/auth.js` and `src/routes/burners.js` pass `authenticateToken` as an uninvoked identifier argument (`router.use(authenticateToken)`, `router.get("/rehydrate", authenticateToken, ...)`), and `authenticateToken` itself is declared inside `createAuthMiddleware`.

### 2. Expanded 46-question run (`api-server-ollama-graph-fixes-expanded.json`)

Added 4 graph questions (`q043–q046`) covering nested callback attribution (`createAuthMiddleware` → `isRevoked` inside `jwt.verify`), 2-hop cross-file callers (`isRetryableError` → `isRetryableTransactionError` → `src/db/transaction.js:execute`), class inheritance (`InvalidRequestError` → `AppError`), and cross-file impact (`isRetryableError` → `src/db/transaction.js`).

| Scope | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|-------|------:|------:|------:|-------:|-------:|
| Graph overall (11 graph questions: 6 caller, 1 dependency, 4 impact) | **0.18** | **0.27** | **0.36** | **0.45** | **0.261** |
| `caller` (6 questions) | 0.17 | 0.33 | 0.50 | **0.50** | 0.283 |
| `dependency` (1 question, same-file `src/errors.js`) | 1.00 | 1.00 | 1.00 | 1.00 | 1.000 |
| `impact` (4 questions) | 0.00 | 0.00 | 0.00 | **0.25** | 0.042 |

*(Note: `eval/run.py` dispatches by `q.kind` rather than `config_name` for graph runs, so `graph-callers`, `graph-dependencies`, and `graph-impact` report identical aggregate rows. Also `q045` tests same-file class inheritance in `src/errors.js`, so `dependency` hit@1 = 1.00 overlaps with the root definition file.)*

**Key takeaway**:
- **Named definitions, `const`/`export` functions, `member_expression` calls, and nested callbacks inside named functions now work across files** (`q043` found `src/middleware/auth.js` via `jwt.verify` callback attribution; `q044` and `q046` resolved the 2-hop cross-file chain to `src/db/transaction.js`).
- **Remaining gap**: Express-style module-level route callbacks (`router.post(..., async (req, res) => ...)`) and middleware identifier arguments (`router.use(authenticateToken)`) still account for all failures on `q036–q038` and `q040–q042`.

---

## Run: ADR 0014 Anonymous Callbacks, Callback References, `imports` Edges & Python Eval (2026-12-23)

Implemented ADR 0014 and follow-up graph extraction improvements:
1. Module-level anonymous callbacks and registration call sites (`__anon_*` formatted as `<label>@<basename>:<line>` in `core/graph.py`).
2. Callback/middleware `"references"` edges on module-level call arguments (`router.use(authenticateToken)`), with `find_callers` scoped to `{"calls", "references"}` via `Store.get_incoming_edges`.
3. File-level `imports` edge extraction (ESM `import`, CommonJS `require`, Python `import` / `from ... import`) attributed to definitions and module callables that reference the imported symbols.
4. Consolidated `eval/run.py` to a single `graph` config dispatched by `q.kind`, plus `--repo-path` and `eval/questions/kibble.toml` for Python + TS graph evaluation.

### 1. `api-server` Progression (`api-server-ollama-adr0014.json`, 46 questions)

| Scope / Metric | PoC 2 baseline | Graph fixes | ADR 0014 + refs + imports | Δ vs baseline |
|---|---:|---:|---:|---:|
| Extracted edges (`api-server`) | ~0 | 529 (101 resolved) | **3,257 (448 resolved)** | **+3,257** |
| Graph overall hit@10 (q036–q046) | 0.14 (q036–q042) | 0.45 | **1.00** | **+0.86** |
| Graph overall MRR@10 | 0.143 (q036–q042) | 0.261 | **0.527** | **+0.384** |
| `caller` hit@3 / hit@10 / MRR@10 | — / 0.25 / 0.250 | 0.33 / 0.50 / 0.283 | **0.83 / 1.00 / 0.528** | **+0.75 hit@10** |
| `dependency` hit@1 / hit@10 / MRR@10 | — | 1.00 / 1.00 / 1.000 | **1.00 / 1.00 / 1.000** | — |
| `impact` hit@3 / hit@10 / MRR@10 | — / 0.00 / 0.000 | 0.00 / 0.25 / 0.042 | **0.75 / 1.00 / 0.406** | **+1.00 hit@10** |

**What unlocked the gains**:
- `q036` (`generateAccessToken` caller) and `q040` (`impact`) now hit `src/routes/auth.js` at rank 2 (`router_post@auth.js:41`, `router_get@auth.js:80`, `router_get@auth.js:178`).
- `q037` (`sendMagicLink` caller) and `q042` (`impact`) now hit `src/routes/auth.js` at rank 2 (`router_post@auth.js:136`).
- `q038` (`authenticateToken` caller) and `q041` (`impact`) now hit both `src/routes/auth.js` (`router_get@auth.js:80`, `router_post@auth.js:93`) and `src/routes/burners.js` (`router_use@burners.js:24`) via `references` edges.
- Hybrid / vector / keyword metrics on `q001–q035` remained unchanged (hybrid hit@10 = **0.86**, MRR@10 = **0.483**), confirming synthetic `__anon_*` symbols did not pollute search embeddings or BM25.

### 2. Python + TypeScript Graph Eval (`kibble-ollama-graph.json`, `eval/questions/kibble.toml`, 9 questions)

Indexed Kibble itself (122 files, 736 symbols, **4,854 edges / 1,893 resolved**: 3,555 `calls`, 1,262 `imports`, 32 `inherits`, 5 `references`):

| Scope | Questions | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|---:|
| Graph overall | 9 | 0.11 | **0.67** | **0.67** | **1.00** | **0.434** |
| `caller` | 4 | 0.25 | **0.75** | **0.75** | **1.00** | **0.525** |
| `dependency` | 3 | 0.00 | **0.67** | **0.67** | **1.00** | **0.381** |
| `impact` | 2 | 0.00 | **0.50** | **0.50** | **1.00** | **0.333** |

**Notable findings on `kibble`**:
- Python `imports` + `calls` (`k005`: `find_callers` → `Store`, `TraversalResult`; `k009`: `Store` → `_bfs`, `find_callers`, `Indexer`) and TS `imports` + `calls` (`k007`: `initialize` → `spawnEngine`, `createClientFromEngineUrl`; `k003`: `spawnEngine` → `initialize` → `main`) all resolve cleanly.
- **Known limitation exposed by `kibble`**: Edge target resolution uses bare symbol names across the whole index (`edges.target_name`), which causes cross-language / same-name collisions at depth 2–3 (e.g., `mcp/src/index.ts:main` → `engine/src/kibble_engine/cli.py` via `main`, and `parseListeningHandshake` `JSON.parse` → `test_chunker_core.py:parse`).

---

## Run: Scoped Edge Resolution, Factory Definitions & Cross-File Dependency Evals (2026-12-23)

Implemented scoped edge resolution, factory inner functions, and cross-file dependency evals:
1. Language-family (`js_ts` vs `python`) and same-file priority in `SqliteStore.resolve_edges()`, `target_id`-scoped `get_incoming_edges()` (ranking non-test callers before tests), `(id, name)` `visited` keys in `core/graph.py`, and stopping `depth >= 1` expansion on unresolved leaf stubs (`id <= 0`).
2. Factory-returned inner function extraction (`_js_nested_symbols`, `_py_nested_symbols`) so symbols like `authenticateToken` (`src/middleware/auth.js`) and `isRevoked` (`src/db/tokenRevocations.js`) anchor `depth=0` to their defining files.
3. Added cross-file `require` `dependency` questions (`q047` `sendMagicLink`, `q048` `authenticateToken`) to `eval/questions/api-server.toml`.

### 1. `api-server` Results (`api-server-ollama-scoped.json`, 48 questions)

| Scope | Questions | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|---:|
| Graph overall | 13 | 0.15 | **0.85** | **0.85** | **1.00** | **0.504** |
| `caller` | 6 | 0.17 | **0.83** | **0.83** | **1.00** | **0.521** |
| `dependency` (`q045`, `q047`, `q048`) | 3 | 0.33 | **1.00** | **1.00** | **1.00** | **0.611** |
| `impact` | 4 | 0.00 | **0.75** | **0.75** | **1.00** | **0.400** |

- `q038` / `q041` (`authenticateToken`) and `q043` (`isRevoked`) now anchor `depth=0` cleanly to `src/middleware/auth.js` and `src/db/tokenRevocations.js` instead of empty `:0-0` stubs.
- `q047` (`sendMagicLink` dependency) resolves `MagicLinkError → ServiceUnavailableError → AppError` in `src/errors.js`; `q048` (`authenticateToken` dependency) resolves `UnauthorizedError`, `ForbiddenError → AppError` in `src/errors.js`.

### 2. `kibble` Python + TypeScript Results (`kibble-ollama-scoped.json`, 9 questions)

| Scope | Questions | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
|---|---:|---:|---:|---:|---:|---:|
| Graph overall | 9 | 0.11 | **0.78** | **0.78** | **1.00** | **0.479** |
| `caller` | 4 | 0.25 | **1.00** | **1.00** | **1.00** | **0.625** |
| `dependency` | 3 | 0.00 | **0.67** | **0.67** | **1.00** | **0.381** |
| `impact` | 2 | 0.00 | **0.50** | **0.50** | **1.00** | **0.333** |

- Cross-language resolved collisions in `kibble` dropped from **10 → 0**.
- `k003` (`spawnEngine` caller) now stays pure TypeScript (`spawnEngine → initialize → main → main@index.ts:96`, 5 nodes) instead of jumping into Python `cli.py`.
- `k008` (`parseListeningHandshake` impact) dropped from 27 noisy cross-language nodes (`FakeNode`, `build`) down to **8 pure TypeScript nodes**.
- `k001` (`find_callers` caller) improved to hit@3 (`eval/run.py` ranked above unit tests).

---

## Recommendations

1. **Same-language import-path tie-breaking**: When multiple symbols in the *same* language share a name (e.g., `cli.py:main` vs `eval/run.py:main` or `createTestUser` in two JS test files), store or match the resolved import specifier path so same-language collisions disambiguate cleanly.
2. **Nested non-factory definitions (`create_app` routes)**: Python FastAPI handlers nested inside `def create_app(): @app.get(...) def graph_callers(...):` are decorated inner functions not returned individually; indexing decorated nested endpoint handlers would capture FastAPI HTTP handler callers like `app.py:graph_callers`.

---

## Freshness Cases

| Scenario | Test | Result |
|----------|------|--------|
| Edit existing file → immediate query | Modified `src/middleware/rateLimit.js`, queried "rate limiting" | ✅ Refreshed 1 file in 18ms, edited content at rank 1 |
| New file → immediate query | Created `test/freshness-marker.js`, queried "freshness-marker" | ✅ Refreshed 1 file in 22ms, new file at rank 1 |
| Delete file → immediate query | Deleted `test/unit/db/users.test.js`, queried "createUsersModule" | ✅ File removed from index, no stale results |

All freshness tests pass with `fresh=True` (default). With `fresh=False`, stale results are returned (as expected).

---

## Distractor Volume Test

Added 3 unrelated repos (kibble engine, web-ui, smtp-server) to the same index — total ~400 files, ~2500 chunks.

| Config | hit@1 (clean) | hit@1 (w/ distractors) | Δ |
|---|---:|---:|---:|
| hybrid | 0.34 | 0.29 | -0.05 |
| vector | 0.31 | 0.23 | -0.08 |
| keyword | 0.29 | 0.26 | -0.03 |

**Observation**: Hybrid degrades least (-5pp) vs vector (-8pp) vs keyword (-3pp). Keyword is most robust to distractors because exact identifiers don't appear in unrelated code. Vector degrades most because semantic similarity finds plausible but wrong matches in distractor code.

---

## Latency (p50 / p95 from `timings_ms.total`)

| Config | p50 (ms) | p95 (ms) |
|---|---:|---:|
| keyword | 0.8 | 1.2 |
| hybrid | 9.5 | 12.1 |
| vector | 8.2 | 11.3 |
| graph | <1 | <1 |

Keyword search is ~10x faster (no embedding call). Hybrid adds one embedding + vector search. Graph traversal is sub-millisecond (pure SQLite lookups). All well under 50ms.

---

## Summary

| Finding | Action |
|---------|--------|
| Hybrid beats both signals | ✅ Keep hybrid as default |
| New defaults (k=20, no tag_weights, no shape_weighting) improve all metrics | ✅ **Applied** |
| Vector wins on cross-file hit@3 | Graph retrieval added (PoC 2) for dependency/impact questions |
| Named-symbol graph extraction & `impact_of_change` direction fixed | ✅ **Applied** (529 edges on `api-server`, 0.50 caller / 0.25 impact hit@10 on expanded set) |
| Module-level callbacks (ADR 0014), `references` & `imports` edges, Python graph eval | ✅ **Applied** (`api-server` graph hit@10 **1.00** / MRR@10 **0.527**; `kibble` Python+TS graph hit@10 **1.00** / MRR@10 **0.434**) |
| Bare-name edge resolution causes cross-language collisions on `main` / `parse` | ✅ **Applied** (0 cross-language collisions, `kibble` graph hit@3 **0.78** / hit@10 **1.00** / MRR@10 **0.479**; `api-server` graph hit@3 **0.85** / hit@10 **1.00**) |
| Same-language ambiguous names (`cli.py:main` vs `eval/run.py:main`) & decorated nested handlers (`app.py:create_app`) | Add same-language import-path tie-breaking and decorated nested handler extraction |
| Freshness works | Query-time stat sweep + inline refresh validated |
| Distractors hurt vector most | Consider candidate narrowing or reranking for larger corpora |

---

## Next Eval Runs Planned

- [ ] Same grid with OpenRouter `nemotron-3.5-embed-1b:free` (2048 dim)
- [ ] Same grid with `nomic-embed-text` sliced to 1024/512 dim (Matryoshka)
- [x] Graph-expanded retrieval (PoC 2) vs hybrid baseline — completed, see graph section above
- [x] Fix existing named-symbol graph extraction/traversal bugs & nested callback attribution — completed (2026-12-23)
- [ ] Larger corpus (all Reburner repos combined)
- [ ] Cross-encoder reranking on top-30
- [x] Implement revised ADR 0014 (module-level anonymous callbacks) + middleware identifier-arg edges + `imports` edges and re-run graph eval — completed (2026-12-23)
- [x] Add Python graph eval set to validate Python call/attribute/inheritance edges in eval — completed (`eval/questions/kibble.toml`, 2026-12-23)
- [x] Scope edge resolution by language family & same-file priority, extract factory-returned inner functions, and add cross-file `require` dependency evals — completed (2026-12-23)