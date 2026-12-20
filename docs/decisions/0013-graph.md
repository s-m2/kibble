# 0013. Graph: symbols, edges, and bounded traversal

- Status: proposed
- Date: 2026-12-20

## Context

PoC 1 built vector + keyword search over AST chunks. The store schema already has `symbols` and `edges` tables (empty during PoC 1), and `Store.replace_file` accepts `symbols` and `edges`. What's missing:

- Edge extraction from source code (calls, imports, inheritance)
- Populating the edges table during indexing
- `resolve_edges()` is never called after indexing
- Graph traversal tools (`find_callers`, `get_dependencies`, `impact_of_change`)
- Graph-aware retrieval in the eval

## Decision

### Edge model

An edge is a directed relationship: `source_symbol --kind--> target_name`.

Kinds: `calls`, `imports`, `inherits`.

`target_name` is the name as written in source (unresolved). `target_symbol` (the resolved symbol id) is filled by `resolve_edges()` when the name maps to exactly one symbol; ambiguous names stay unresolved (known v1 limitation).

### Edge extraction

Edges are extracted by the tree-sitter chunker during `chunk_file`. Each language adapter (`languages.py`) gains an `edges(node, source) -> list[tuple[str, str]]` callback that returns `(kind, target_name)` pairs found within a definition node:

| Language | Calls | Imports | Inherits |
|----------|-------|---------|----------|
| Python | `call` → `func` | `import` / `import_from` → module | `class_def` → `bases` |
| TS/JS | `call_expression` → callee | `import_statement` → module | `class_declaration` → `extends` / `implements` |

`edges()` is called on definition nodes (functions, methods, classes) during chunking. It must not descend into nested definition nodes — nested symbols are processed as separate units and collect their own edges. This avoids double-counting calls inside methods when processing a class.

Import edges at module level (no enclosing symbol) are skipped in v1.

### Pipeline integration

1. Chunker collects edges as `(source_symbol_name, kind, target_name)` during `_units_for_node`
2. `_emit()` resolves symbol names to indices (position in `ParsedFile.symbols`) → `EdgeRecord`
3. `ParsedFile` gains an `edges: list[EdgeSpec]` field
4. Indexer `_commit()` passes `edges` to `Store.replace_file()`
5. `Refresher.refresh()` calls `store.resolve_edges()` after indexing to link unresolved edges

### Graph traversal

New core module `engine/src/kibble_engine/core/graph.py` with:

- `find_callers(symbol, max_depth=3, max_nodes=100)` — transitive callers (BFS up the call graph)
- `get_dependencies(symbol, max_depth=3, max_nodes=100)` — transitive imports/inherits
- `impact_of_change(symbol, max_depth=3, max_nodes=100)` — callers + callees combined, with `truncated` flag when limits hit

Traversal uses `get_callers` / `get_callees` from the store. Bounded by `max_depth` and `max_nodes` to prevent runaway queries on large graphs.

### Open questions

- **Type-aware resolution**: name-based matching can't distinguish two `validate` functions in different modules. A TS compiler-API resolver (Beyond PoC) would fix this.
- **Cross-file edges**: `target_name` may resolve to a symbol in another file. `resolve_edges()` handles this since it searches all symbols.
- **Edge freshness**: edges are recomputed on every `replace_file`, so they're always consistent with the current source.

## Consequences

- `symbols` and `edges` tables are no longer empty after indexing
- MCP server gains `find_callers`, `get_dependencies`, `impact_of_change` tools
- HTTP API gains `/graph/callers/{symbol}`, `/graph/dependencies/{symbol}`, `/graph/impact/{symbol}` endpoints
- Eval harness gains graph retrieval mode and graph questions
- Schema version stays at 1 (tables already exist)
