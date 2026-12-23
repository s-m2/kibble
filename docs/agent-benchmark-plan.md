# Plan: OpenCode A/B Agent Benchmark with Kibble MCP

Benchmark how much Kibble MCP improves (or changes) coding-agent efficiency and correctness on a realistic multi-file implementation task in `api-server`.

---

## 1. Experimental Setup & Isolation

Run two isolated headless OpenCode agents on identical copies of `eval/.repos/api-server` (`8ae04c353f8053ad8d8e3da9f0ca99a2f6b97e5d`):

| Dimension | Arm A — Baseline (No Kibble) | Arm B — Treatment (Kibble MCP) |
|---|---|---|
| **Workspace** | Fresh copy `/tmp/opencode/bench-baseline` | Fresh copy `/tmp/opencode/bench-kibble` |
| **Model** | Pinned via `--model <provider/model>` | Identical `--model <provider/model>` |
| **OpenCode flags** | `--standalone --auto --archived --format json` | Identical flags |
| **State isolation** | Isolated `OPENCODE_DB` + `XDG_CONFIG_HOME` (no global MCP servers) | Isolated `OPENCODE_DB` + project `.opencode/opencode.json` |
| **Embedder** | None | Local Ollama `nomic-embed-text` (`doc_prefix = "search_document: "`, `query_prefix = "search_query: "`), pre-indexed before timing (`kibble-engine index`) |
| **MCP config** | None | Published `@kibble-ai/mcp@latest` (`type: "local"`, `protocol: "legacy"`) |
| **Agent instructions** | Unmodified `api-server/AGENTS.md` | `api-server/AGENTS.md` + Kibble snippet (`docs/mcp-client.md`) |
| **Task prompt & spec** | Identical prompt + identical task doc | Identical prompt + identical task doc |

- Run **3 trials per arm** (alternating Arm A / Arm B) to measure variance and report median + min/max.
- Record Kibble pre-index time separately from agent task duration.

---

## 2. Benchmark Task Specification (`eval/tasks/api-server-burner-note.md`)

Do **not** name target files in the task spec so both agents must discover conventions and wiring across the repository.

### Task: Single-Burner Detail & Usage Note Update
`api-server` currently supports listing, creating, toggling (`PUT`), and deleting burners, but lacks single-burner fetch and note updates:

1. **`GET /api/burners/:id`**:
   - Fetch one burner owned by the authenticated user (including its sender count).
   - Return `401` if unauthenticated, `400` on invalid `:id`, `404` if missing, `403` if owned by another user, and `200` `{ data: ... }` on success.
2. **`PATCH /api/burners/:id/note`**:
   - Update `usage_note` on a burner owned by the authenticated user.
   - Reuse the repository's existing `usage_note` validation rules, `:id` validation, ownership checks, `AppError` classes, DB factory DI pattern, and `{ data: ... }` response envelope.
3. **Verification**:
   - Add unit tests matching the repo's `mock-pool` DI + `supertest` conventions.
   - `npm run test:unit`, `npm run lint`, and `npm run format:check` must pass (no Docker/Postgres required).

---

## 3. Metrics & Telemetry Collection

Capture live NDJSON output (`opencode run --format json`) and full session exports (`opencode session export <sessionID>`), plus post-run verification:

### Exploration & Tool Usage
- Total tool calls
- File `read` calls, unique files read, duplicate re-reads, and total lines/bytes read
- `grep` and `glob` calls
- `shell` calls (separating exploration vs `npm` test/lint verification)
- Kibble MCP calls (Arm B), broken down by `search`, `find_callers`, `get_dependencies`, `impact_of_change`, `index`, `status` (parsed from `execute` JS scripts under default `codemode: true` or direct tool calls if `codemode: false`)
- `edit` / `write` calls

### Token & Context Usage
- Total input tokens, output tokens, cache read/write tokens
- Peak single-step input context size
- Total LLM steps/turns and reported cost

### Latency & Objective Correctness
- Wall-clock duration (seconds)
- Agent's `npm run test:unit`, `npm run lint`, `npm run format:check` pass/fail
- Held-out verification test suite (`eval/tasks/api-server-burner-note.verify.test.js`), injected and run **after** the agent finishes to grade edge cases (`401`, `400`, `403`, `404`, `200` `{ data: ... }`)

---

## 4. Planned Implementation Artifacts (After Package Publish)

1. `eval/tasks/api-server-burner-note.md` — shared task specification doc.
2. `eval/tasks/api-server-burner-note.verify.test.js` — held-out Vitest verification suite.
3. `eval/benchmark_agents.py` — automated orchestrator, session-export parser, and Markdown/JSON report writer (`eval/results/agent-benchmark-*.json`, summarized in `docs/eval-results.md`).
