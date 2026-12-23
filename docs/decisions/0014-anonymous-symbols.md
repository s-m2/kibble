# 0014. Anonymous callable symbols for graph traversal

- Status: accepted (revised 2026-12-23)
- Date: 2026-12-20

## Context

PoC 2 graph traversal (`find_callers`, `get_dependencies`, `impact_of_change`) only
records edges whose source is a named top-level or class-member symbol (`function`,
`method`, `class`). In Express/Fastify/event-driven codebases, many call sites live inside
**unparented, module-level anonymous callbacks** passed to registration calls or module
exports:

```js
// src/routes/auth.js (module scope — no enclosing named function)
router.post("/dev-login", devLoginLimiter, validateEmail, async (req, res, next) => {
  const token = generateAccessToken(user);
});
```

Because `router.post(...)` is a top-level `expression_statement` (not a named symbol),
the chunker creates a `"statements"` unit (`name=None`) and skips edge extraction
entirely. As a result:

- Call edges originating inside module-level anonymous route handlers/callbacks are lost.
- `find_callers("generateAccessToken")` and `impact_of_change("generateAccessToken")`
  miss `src/routes/auth.js`.

Initial PoC 2 eval results (`caller` hit@10 = 0.25, `impact` hit@10 = 0.00) were also
compounded by extraction/traversal bugs (`impact_of_change` traversing outgoing edges
only, `chunker.py` passing wrapped `export_statement` / `decorated_definition` nodes,
`_js_edges` missing `lexical_declaration` and `member_expression`, and `_py_call_edges`
using wrong tree-sitter field names). Those bugs are tracked separately in
`languages.py`) and fixed before implementing this ADR.

## Decision

### 1. Distinguish nested callbacks from module-level anonymous callbacks

- **Inside named functions/methods**: Do **not** mint synthetic `__anon_*` symbols for
  inline callbacks (`arr.map(x => foo(x))`, `new Promise(r => bar(r))`, Python `lambda`
  inside `def`). Instead, `_js_call_edges` and `_py_call_edges` descend into those
  anonymous nodes and attribute their calls directly to the enclosing named symbol.
  This avoids inflating the symbol table and `max_depth` hop counts for trivial inline
  closures.
- **Unparented / module-level callbacks**: Extract synthetic graph symbols **only**
  when an anonymous callable (`arrow_function`, `function_expression`, `function`,
  `generator_function` in TS/JS; `lambda` in Python) has **no enclosing named symbol**
  — e.g., arguments to top-level registration calls (`router.post(...)`, `app.use(...)`,
  `addEventListener(...)`) or anonymous module exports (`module.exports = () => ...`,
  `export default () => ...`).

### 2. Hook into chunker statement/edge extraction, not `describe()`

`LanguageSpec.describe()` (`languages.py`) is only called on top-level AST nodes and
class members in `chunker.py:_units_for_node()`. A route handler inside
`router.post('/dev-login', ..., (req, res) => { ... })` sits inside an
`expression_statement` → `call_expression` → `arguments` → `arrow_function`, which
`describe()` never visits.

Instead, extend `LanguageSpec` / `chunker.py` for `"statements"` units (or a dedicated
module-level callback extractor called from `_units_for_node` when `described is None`):

1. Walk module-level `expression_statement` / `export_statement` subtrees to locate
   anonymous callables (`arrow_function`, `function_expression`, etc.).
2. Generate a synthetic symbol record per module-level anonymous callable:

   ```text
   __anon_<line>_<col>_<label>
   ```

   where `<label>` is derived from the registration call target / route path if
   available (e.g. `__anon_37_2_router_post`) or the file stem (`__anon_37_2_auth`),
   with `kind = "function"` and `parent_symbol = None`.
3. Deduplicate by byte span `(start_byte, end_byte)` so nested anonymous callbacks
   attribute calls to the innermost anonymous symbol rather than duplicating edges.
4. Extract call edges from each anonymous callable's body with `source_index` pointing
   to that synthetic symbol in `ParsedFile.symbols`.

*(Note: Passing a function by reference as middleware, e.g. `router.use(authenticateToken)`
or `router.get("/rehydrate", authenticateToken, ...)`, is an identifier reference rather
than a call expression. Capturing those requires a separate `"references"` or middleware
edge rule and is noted under Consequences / Follow-up.)*

### 3. User-facing visibility & collapse rules

Synthetic `__anon_*` symbols exist in SQLite (`symbols` and `edges`) so edge resolution
and multi-hop BFS work uniformly, but they should not leak raw `__anon_*` identifiers as
primary user-facing symbols:

- **When a named ancestor exists** (`parent_symbol` is not `None`): collapse to the
  nearest named ancestor (`parent_symbol`).
- **When at module scope** (`parent_symbol` is `None`, the common case for route
  handlers): preserve the node with its `file_path`, `start_line`, `end_line`, and a
  human-readable synthetic display name (e.g. `router.post('/dev-login')` or
  `<anonymous>@auth.js:37`), rather than dropping the node or collapsing to `None`.
- **Edge re-stitching & `max_depth`**: When collapsing intermediate `__anon_*` nodes in
  `core/graph.py` or API/MCP formatting, re-stitch `source -> __anon -> target` into
  `source -> target` (so `edges` never reference a hidden node) and avoid counting an
  anonymous wrapper hop against `max_depth` where possible.

## Consequences

- **No symbol bloat in functional code**: `.map()`, `.filter()`, and in-function
  `lambda`s do not create extra rows in `symbols`, while module-level route handlers and
  callbacks gain full call-graph coverage.
- **`SYMBOL_KINDS` unchanged**: synthetic nodes use `kind = "function"`.
- **Module-level route handlers preserve file/line provenance**: `find_callers` and
  `impact_of_change` return the route file (`src/routes/auth.js`) and exact line range
  even when there is no enclosing named function.
- **Middleware references remain separate**: `router.use(authenticateToken)` is an
  argument identifier, not a `call_expression`; supporting identifier-arg edges is the
  next logical step if middleware impact recall needs to improve further.

## Open questions

- Should module-level anonymous symbols be gated behind `[graph] extract_anonymous = true`?
- Should MCP/HTTP graph endpoints accept `include_anonymous: bool = false` for debugging?
- Should top-level `call_expression` arguments that are bare identifiers (like
  `router.use(authenticateToken)`) also emit `"calls"` or `"uses"` edges?
