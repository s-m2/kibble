#!/usr/bin/env node
import { VERSION } from "./version.js";
import { initialize, run, shutdown } from "./server.js";

// Parse command line arguments
const args = process.argv.slice(2);

function printUsage(): void {
  console.error(`
kibble-mcp ${VERSION} - Codebase intelligence for coding agents

Usage:
  kibble-mcp <repo> [--config <path>] [--engine-env <KEY=VALUE>]

Arguments:
  <repo>              Repository root path (required)
  --config <path>     Embedder config TOML path (optional)
  --engine-env <K=V>  Environment variable for engine process (repeatable)
  --help              Show this help

Environment:
  KIBBLE_ENGINE_CMD   Override engine command (dev only)
  KIBBLE_TOKEN        If set, engine requires this bearer token

Examples:
  kibble-mcp /path/to/repo
  kibble-mcp /path/to/repo --config .kibble/ollama.toml
  KIBBLE_ENGINE_CMD="uv run --project ../engine kibble-engine serve" kibble-mcp /path/to/repo
`);
}

async function main(): Promise<void> {
  if (args.includes("--help") || args.includes("-h") || args.length === 0) {
    printUsage();
    process.exit(args.length === 0 ? 1 : 0);
  }

  let repo = args[0];
  let config: string | undefined;
  const engineEnv: Record<string, string> = {};

  for (let i = 1; i < args.length; i++) {
    if (args[i] === "--config" && i + 1 < args.length) {
      config = args[++i];
    } else if (args[i] === "--engine-env" && i + 1 < args.length) {
      const nextArg = args[++i];
      if (!nextArg) continue;
      const parts = nextArg.split("=", 2);
      const key = parts[0];
      const value = parts[1];
      if (key && value) engineEnv[key] = value;
    }
  }

  // Resolve repo to absolute path
  repo = new URL(`file://${repo}`).pathname;

  console.error(`kibble-mcp ${VERSION} starting...`);
  console.error(`Repository: ${repo}`);
  if (config) console.error(`Config: ${config}`);

  // Handle shutdown signals
  let shuttingDown = false;
  const handleSignal = async () => {
    if (shuttingDown) return;
    shuttingDown = true;
    console.error("Shutting down...");
    await shutdown();
    process.exit(0);
  };

  process.on("SIGINT", handleSignal);
  process.on("SIGTERM", handleSignal);
  process.on("beforeExit", handleSignal);

  try {
    // Filter out undefined values from process.env
    const cleanEnv: Record<string, string> = {};
    for (const [k, v] of Object.entries(process.env)) {
      if (v !== undefined) cleanEnv[k] = v;
    }
    await initialize(repo, config, {
      env: { ...cleanEnv, ...engineEnv },
      onStdout: (line) => console.error(`[engine] ${line}`),
      onStderr: (line) => console.error(`[engine] ${line}`),
    });
    console.error("Engine ready. MCP server listening on stdio.");
    await run();
  } catch (e) {
    console.error(`Fatal error: ${e instanceof Error ? e.message : String(e)}`);
    await shutdown();
    process.exit(1);
  }
}

main();