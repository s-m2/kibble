# @kibble-ai/mcp

The TypeScript half of [Kibble](https://github.com/s-m2/kibble): an MCP server that
exposes codebase-intelligence tools to coding agents, and launches the Python engine
(`kibble-engine`) as a local sidecar.

## Tools

| Tool | Description |
|------|-------------|
| `search` | Hybrid vector + keyword search with freshness metadata |
| `index` | Start or refresh indexing of a repository (async job) |
| `index_status` | Poll the status of an indexing job |
| `index_list` | List all indexing jobs |
| `status` | Show index contents and pending changes for a repo |

## Development

The launcher normally starts the engine with `uvx`. During development, point it at
your working tree instead:

```bash
export KIBBLE_ENGINE_CMD="uv run --project ../engine kibble-engine serve"
```

## Usage

```bash
# Build
npm run build

# Typecheck
npm run typecheck

# Test
npm test

# Run the MCP server (stdio)
kibble-mcp /path/to/repo [--config /path/to/config.toml]
```

## Configuration

The MCP server requires a per-repo embedder config at `<repo>/.kibble/config.toml`.
See `docs/mcp-client.md` for full OpenCode setup instructions.
