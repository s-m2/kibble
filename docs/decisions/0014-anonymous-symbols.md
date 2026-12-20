# 0014. Anonymous callable symbols for graph traversal

- Status: proposed
- Date: 2026-12-20

## Context

PoC 2 graph traversal (`find_callers`, `get_dependencies`, `impact_of_change`) only
traverses named symbols (function declarations, class methods, named `const f = ...`).
Anonymous function expressions and arrow functions — commonly used as route handlers,
event callbacks, and higher-order function arguments — are not extracted as graph
symbols. This means:

- Call edges originating inside anonymous functions are lost
  (e.g., `app.post('/burners', (req, res) => { createBurner(...) })` — the
  `createBurner` call edge from the anonymous handler is never recorded)
- `find_callers` misses callers that go through anonymous wrappers
- `get_dependencies` misses imports/inherits inside anonymous callbacks
- `impact_of_change` undercounts affected code

Eval results confirm the limitation: graph caller hit@10 is 0.25, graph impact
hit@10 is 0.00, far below hybrid's 0.86.

## Decision

### Extract anonymous callables as graph symbols

Enhance `languages.py` (`_js_describe` and `_py_describe`) to detect anonymous
callable nodes at definition-body scope:

| Language | Node types |
|----------|-----------|
| TS/JS | `arrow_function`, `function_expression` without a `name` field |
| Python | `lambda` expressions |

For each anonymous callable found directly in a definition body or as a direct
argument to a registration call (`router.post`, `app.use`, `addEventListener`,
etc.), generate a synthetic symbol name:

```
__anon_<line>_<col>_<parent>
```

Example: `__anon_67_3_generateAccessToken`

Add these as kind `"function"` symbols so they become graph nodes with
`chunk_index` pointing to their chunk. Calls inside the anonymous body are
attributed to that anonymous symbol:

```
__anon_67_3_generateAccessToken --calls--> createBurner
__anon_67_3_generateAccessToken --calls--> log
```

### Attribution rules

- Anonymous symbols are children of their enclosing named symbol
  (`parent_symbol` is set to the enclosing function/class name)
- Edges from nested anonymous functions are attributed to the innermost
  anonymous symbol, not the parent
- Anonymous symbols are extracted once per definition; duplicate extraction
  is prevented by byte-offset dedup

### User-facing visibility

Anonymous symbols exist in the graph for edge resolution but are **collapsed in
MCP tool and HTTP API responses**. Traversal output shows the nearest named
ancestor instead of `__anon_*`:

- `find_callers("createBurner")` returns `generateAccessToken` (the named
  parent of the anonymous handler), not `__anon_67_3_generateAccessToken`
- `get_dependencies` and `impact_of_change` similarly collapse to named
  ancestors

### Edge cases

| Case | Handling |
|------|----------|
| Deeply nested anonymous functions (`() => () => foo()`) | Each level gets its own symbol; BFS `visited` set prevents cycles |
| Anonymous as module-level export (`module.exports = () => {}`) | Extracted as symbol attached to module |
| IIFE (`(function() { })()`) | Extracted; internal calls attributed |
| Recursive anonymous functions | Self-edge; `visited` set prevents infinite traversal |

## Consequences

- Graph recall improves: anonymous callbacks no longer drop call/import edges
- `SYMBOL_KINDS` unchanged (anonymous functions use kind `"function"`)
- Graph node count increases ~10–30%; traversal latency stays <2ms
- `ParsedFile.edges` gains edges with `source_index` pointing to anonymous
  symbol indices
- New ADR documents the naming convention and visibility rule

## Open questions

- Should anonymous symbols be configurable (`[graph] extract_anonymous`)?
- Should the collapse rule be overridable (`--include-anonymous`)?
- Does extracting lambdas as symbols create too many nodes in functional-heavy
  codebases? Measure after implementation.
