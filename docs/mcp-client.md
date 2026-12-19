# Kibble MCP client setup (OpenCode and others)

This doc describes how to configure a coding agent (OpenCode, Claude Code, Cursor,
etc.) to use Kibble via the `@kibble-ai/mcp` MCP server. It is written from the
perspective of a **consumer project** — a repository you want Kibble to index — not
from the Kibble repo itself.

## 1. Project setup (once per repo)

In each repo you want Kibble on:

```bash
cd /path/to/my-project

# Create .kibble directory (gitignored)
mkdir -p .kibble

# Create embedder config — pick Ollama (local/private) or OpenRouter (free tier)
cat > .kibble/config.toml <<'EOF'
[embedder]
base_url = "http://localhost:11434/v1"
model     = "nomic-embed-text"
doc_prefix = "search_document: "
query_prefix = "search_query: "
concurrency   = 2
max_input_chars = 4000
EOF

# Pull the model (one-time, for Ollama)
ollama pull nomic-embed-text

# Add .kibble/ to .gitignore (the index is a per-machine build artifact)
echo ".kibble/" >> .gitignore
```

**Why per-project**: Kibble builds a separate SQLite index (`.kibble/index.db`) per
repository, and the embedder config is per repo because different projects may use
different embedding models. Secrets (API keys) go in `.env` (also gitignored), never
in config files.

## 2. OpenCode MCP configuration

OpenCode reads MCP server config from `~/.opencode/mcp.json` (or
`~/.config/opencode/mcp.json`). Add Kibble as a **per-project** server:

```json
{
  "mcpServers": {
    "kibble-myproject": {
      "command": "npx",
      "args": [
        "@kibble-ai/mcp@latest",
        "/path/to/my-project"
      ]
    }
  }
}
```

| Field | Purpose |
|-------|---------|
| `command` | `npx` (or `bunx`, `pnpm dlx`) to run `@kibble-ai/mcp` |
| `args[0]` | Absolute path to the repo root (required by Kibble MCP) |
| `--config` | Optional path to `<repo>/.kibble/config.toml` (defaults to that path) |

Once configured, OpenCode automatically exposes Kibble's tools:
`search`, `index`, `index_status`, `index_list`, `status`.

### During development (working-tree engine)

If you're actively developing Kibble itself, point the MCP at your working-tree engine
instead of the published package:

```json
{
  "mcpServers": {
    "kibble-myproject": {
      "command": "npx",
      "args": [
        "@kibble-ai/mcp@latest",
        "/path/to/my-project"
      ],
      "env": {
        "KIBBLE_ENGINE_CMD": "uv run --project /home/virgo/workspace/kibble/engine kibble-engine serve"
      }
    }
  }
}
```

## 3. Environment variables

The engine needs the embedder API key. Put this in `~/.env` (OpenCode loads it
automatically) or in the project's `.env`:

```bash
# For Ollama (local): no key needed
# For OpenRouter:
OPENROUTER_API_KEY=sk-or-v1-...
```

The engine's session loader reads project `.env` underneath the real environment — the
real environment wins.

## 4. AGENTS.md snippet for consumer projects

The MCP config makes Kibble's tools available, but it doesn't tell the agent **when**
to use them. Add this to the consumer project's `AGENTS.md` so the agent prefers
Kibble over manual grep/read for codebase questions:

```markdown
## Kibble codebase intelligence

Kibble indexes this repo for fast, fresh code answers. Prefer Kibble over grep/read
when asking about:

- "Where is X defined?" (identifier search)
- "How does Y work?" (natural language search)
- "What calls Z?" (cross-file usage)
- "What changed recently?" (freshness-aware search)

Available tools: `search`, `index`, `index_status`, `index_list`, `status`.

Index lives in `.kibble/index.db` (gitignored). Config in `.kibble/config.toml`.
Re-index after significant edits by calling the `index` tool.
```

## 5. Verification

Test from the command line before relying on it in OpenCode:

```bash
# Test the engine directly
uv run kibble-engine doctor --config /path/to/my-project/.kibble/config.toml
uv run kibble-engine index --repo /path/to/my-project
uv run kibble-engine search "how does auth work" --repo /path/to/my-project

# Then in OpenCode, ask: "how does auth work?" — Kibble should answer
```

## 6. What not to do

- ❌ **Don't** put `.kibble/index.db` in git — it's a per-machine build artifact
- ❌ **Don't** put API keys in `.kibble/config.toml` — use `api_key_env` and set the
  key in the environment
- ❌ **Don't** enable Kibble globally for all repos — the index is repo-specific, and
  running embeddings on every repo you open would waste quota

## 7. Future: project detection

Longer term (see `docs/roadmap.md`), OpenCode could auto-detect `.kibble/` in the
current working directory and offer to add Kibble for that project. For now, manual
per-project config in `mcp.json` is the way.