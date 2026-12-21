import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { CallToolRequestSchema, ListToolsRequestSchema, Tool } from "@modelcontextprotocol/sdk/types.js";
import { z } from "zod";

import { KibbleClient, createClientFromEngineUrl, SearchRequest, IndexRequest } from "./client.js";
import { spawnEngine, EngineInfo, killEngine } from "./launcher.js";

// ============================================================================
// Tool definitions
// ============================================================================

const SearchToolSchema = z.object({
  query: z.string().min(1).max(1000).describe("Search query (natural language or identifier)"),
  k: z.number().int().min(1).max(50).default(10).describe("Number of results"),
  mode: z.enum(["hybrid", "vector", "keyword"]).default("hybrid").describe("Search mode"),
  path_prefix: z.string().optional().describe("Only search files under this path prefix"),
  languages: z.array(z.string()).optional().describe("Filter by languages"),
  exclude_tags: z.array(z.string()).default([]).describe("Exclude files with these tags (test, vendor, generated)"),
  fresh: z.boolean().default(true).describe("Refresh index before searching"),
});

const IndexToolSchema = z.object({
  repo: z.string().describe("Repository root path"),
  config: z.string().optional().describe("Embedder config TOML path"),
  max_files: z.number().int().optional().describe("Max files to index in this run"),
});

const StatusToolSchema = z.object({
  repo: z.string().describe("Repository root path"),
  config: z.string().optional().describe("Embedder config TOML path"),
});

const GraphToolSchema = z.object({
  symbol: z.string().min(1).max(200).describe("Symbol name to traverse (function, class, etc.)"),
  max_depth: z.number().int().min(1).max(10).default(3).describe("Maximum traversal depth"),
  max_nodes: z.number().int().min(1).max(10000).default(100).describe("Maximum nodes to visit"),
});

const Tools: Tool[] = [
  {
    name: "search",
    description:
      "Search the codebase using hybrid vector + keyword search. Returns ranked results with freshness metadata.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Search query (natural language or identifier)" },
        k: { type: "number", minimum: 1, maximum: 50, default: 10 },
        mode: { type: "string", enum: ["hybrid", "vector", "keyword"], default: "hybrid" },
        path_prefix: { type: "string", description: "Only search files under this path prefix" },
        languages: { type: "array", items: { type: "string" }, description: "Filter by languages" },
        exclude_tags: {
          type: "array",
          items: { type: "string" },
          default: [],
          description: "Exclude files with these tags (test, vendor, generated)",
        },
        fresh: { type: "boolean", default: true, description: "Refresh index before searching" },
      },
      required: ["query"],
    },
  },
  {
    name: "index",
    description:
      "Start or refresh indexing of a repository. Returns a job ID; poll with index_status to track progress.",
    inputSchema: {
      type: "object",
      properties: {
        repo: { type: "string", description: "Repository root path" },
        config: { type: "string", description: "Embedder config TOML path" },
        max_files: { type: "number", description: "Max files to index in this run" },
      },
      required: ["repo"],
    },
  },
  {
    name: "index_status",
    description: "Get the status of an indexing job.",
    inputSchema: {
      type: "object",
      properties: {
        job_id: { type: "string", description: "Job ID returned by index tool" },
      },
      required: ["job_id"],
    },
  },
  {
    name: "index_list",
    description: "List all indexing jobs.",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "status",
    description: "Show index contents and pending changes for a repository.",
    inputSchema: {
      type: "object",
      properties: {
        repo: { type: "string", description: "Repository root path" },
        config: { type: "string", description: "Embedder config TOML path" },
      },
      required: ["repo"],
    },
  },
  {
    name: "find_callers",
    description:
      "Find transitive callers of a symbol (who calls it, and who calls them). Follows incoming call edges up to max_depth hops.",
    inputSchema: {
      type: "object",
      properties: {
        symbol: { type: "string", description: "Symbol name to traverse" },
        max_depth: { type: "number", minimum: 1, maximum: 10, default: 3 },
        max_nodes: { type: "number", minimum: 1, maximum: 10000, default: 100 },
      },
      required: ["symbol"],
    },
  },
  {
    name: "get_dependencies",
    description:
      "Find transitive dependencies of a symbol (what it imports or inherits from). Follows outgoing import/inheritance edges only.",
    inputSchema: {
      type: "object",
      properties: {
        symbol: { type: "string", description: "Symbol name to traverse" },
        max_depth: { type: "number", minimum: 1, maximum: 10, default: 3 },
        max_nodes: { type: "number", minimum: 1, maximum: 10000, default: 100 },
      },
      required: ["symbol"],
    },
  },
  {
    name: "impact_of_change",
    description:
      "Find all symbols affected by changing a symbol (callers + dependents). Follows outgoing edges of any kind up to max_depth hops.",
    inputSchema: {
      type: "object",
      properties: {
        symbol: { type: "string", description: "Symbol name to traverse" },
        max_depth: { type: "number", minimum: 1, maximum: 10, default: 3 },
        max_nodes: { type: "number", minimum: 1, maximum: 10000, default: 100 },
      },
      required: ["symbol"],
    },
  },
];

// ============================================================================
// Server state
// ============================================================================

interface ServerState {
  engine?: EngineInfo;
  client?: KibbleClient;
  repo?: string;
  config?: string;
  jobPollInterval?: ReturnType<typeof setInterval>;
  pendingJobs: Map<string, { resolve: (v: unknown) => void; reject: (e: Error) => void }>;
}

const state: ServerState = {
  pendingJobs: new Map(),
};

// ============================================================================
// MCP Server
// ============================================================================

const server = new Server(
  {
    name: "kibble-mcp",
    version: "0.0.1",
  },
  {
    capabilities: {
      tools: {},
    },
  },
);

// List tools
server.setRequestHandler(ListToolsRequestSchema, async () => ({
  tools: Tools,
}));

// Call tool
server.setRequestHandler(CallToolRequestSchema, async (request) => {
  const { name, arguments: args } = request.params;

  try {
    switch (name) {
      case "search":
        return await handleSearch(args);
      case "index":
        return await handleIndex(args);
      case "index_status":
        return await handleIndexStatus(args);
      case "index_list":
        return await handleIndexList(args);
      case "status":
        return await handleStatus(args);
      case "find_callers":
        return await handleFindCallers(args);
      case "get_dependencies":
        return await handleGetDependencies(args);
      case "impact_of_change":
        return await handleImpactOfChange(args);
      default:
        throw new Error(`Unknown tool: ${name}`);
    }
  } catch (e) {
    const message = e instanceof Error ? e.message : String(e);
    return {
      content: [{ type: "text", text: `Error: ${message}` }],
      isError: true,
    };
  }
});

// ============================================================================
// Tool handlers
// ============================================================================

async function handleSearch(args: unknown) {
  const parsed = SearchToolSchema.parse(args);
  ensureClient();

  const response = await state.client!.search(parsed, state.repo!, state.config);

  const lines = [
    `Query: ${response.query} (${response.query_shape})`,
    `Weights: vector=${response.weights.vector}, keyword=${response.weights.keyword}`,
    `Keyword terms: ${response.keyword_query || "-"}`,
    `Freshness: ${response.freshness ? "fresh" : "stale"} (${response.freshness?.refreshed_files ?? 0} refreshed, ${response.freshness?.pending_files ?? 0} pending)`,
    response.degraded.length ? `Degraded: ${response.degraded.join(", ")}` : "",
    "",
    "Results:",
  ];

  for (let i = 0; i < response.hits.length; i++) {
    const h = response.hits[i];
    if (!h) continue;
    const loc = `${h.path}:${h.start_line}-${h.end_line}`;
    const sym = h.symbol ? (h.parent_symbol ? `${h.parent_symbol}.${h.symbol}` : h.symbol) : h.kind;
    const ranks = [];
    if (h.vector_rank) ranks.push(`v#${h.vector_rank}`);
    if (h.keyword_rank) ranks.push(`k#${h.keyword_rank}`);
    const rankStr = ranks.length ? ` [${ranks.join(" ")}]` : "";
    lines.push(`${i + 1}. ${h.score.toFixed(4)}  ${loc}  ${sym}${rankStr}`);
    const firstLine = h.content.split("\n")[0] ?? "";
    lines.push(`    ${firstLine.slice(0, 80)}`);
  }

  return { content: [{ type: "text", text: lines.join("\n") }] };
}

async function handleIndex(args: unknown) {
  const parsed = IndexToolSchema.parse(args);
  ensureClient();

  const response = await state.client!.startIndex({
    repo: parsed.repo,
    config: parsed.config ?? null,
    max_files: parsed.max_files,
  });

  // Start polling for completion
  pollJob(response.id);

  return {
    content: [
      {
        type: "text",
        text: `Indexing started: job ${response.id}\nRepo: ${response.repo}\nStatus: ${response.status}\nPoll with index_status tool.`,
      },
    ],
  };
}

async function handleIndexStatus(args: unknown) {
  const { job_id } = z.object({ job_id: z.string() }).parse(args);
  ensureClient();

  const response = await state.client!.getIndexStatus(job_id);

  const lines = [
    `Job: ${response.id}`,
    `Status: ${response.status}`,
    `Repo: ${response.repo}`,
    `Progress: ${response.progress}/${response.total}`,
    `Created: ${new Date(response.created_at * 1000).toISOString()}`,
    response.started_at ? `Started: ${new Date(response.started_at * 1000).toISOString()}` : "",
    response.completed_at ? `Completed: ${new Date(response.completed_at * 1000).toISOString()}` : "",
    response.error ? `Error: ${response.error}` : "",
    response.result ? `Result: ${JSON.stringify(response.result, null, 2)}` : "",
  ].filter(Boolean);

  return { content: [{ type: "text", text: lines.join("\n") }] };
}

async function handleIndexList(args: unknown) {
  ensureClient();
  const response = await state.client!.listIndexJobs();

  if (response.jobs.length === 0) {
    return { content: [{ type: "text", text: "No indexing jobs." }] };
  }

  const lines = ["Jobs:"];
  for (const job of response.jobs) {
    lines.push(
      `${job.id}  ${job.status}  ${job.repo}  ${job.progress}/${job.total}  ${new Date(job.created_at * 1000).toISOString()}`,
    );
  }
  return { content: [{ type: "text", text: lines.join("\n") }] };
}

async function handleStatus(args: unknown) {
  const parsed = StatusToolSchema.parse(args);
  ensureClient();

  // For now, just call index_list which shows status via job results
  // A proper /status endpoint would be better but we don't have one yet
  const response = await state.client!.listIndexJobs();

  return {
    content: [
      {
        type: "text",
        text: `Repo: ${parsed.repo}\nConfig: ${parsed.config || "default"}\nJobs: ${response.jobs.length}`,
      },
    ],
  };
}

async function handleFindCallers(args: unknown) {
  const parsed = GraphToolSchema.parse(args);
  ensureClient();

  const response = await state.client!.findCallers(
    parsed.symbol,
    parsed.max_depth,
    parsed.max_nodes,
  );

  const lines = [
    `Graph: callers of "${response.root}"`,
    `Truncated: ${response.truncated}`,
    `Max depth: ${response.max_depth}, Max nodes: ${response.max_nodes}`,
    "",
    "Nodes:",
  ];

  for (let i = 0; i < response.nodes.length; i++) {
    const n = response.nodes[i]!;
    const loc = `${n.file_path}:${n.start_line}-${n.end_line}`;
    const via = n.via ? ` via ${n.via}` : "";
    lines.push(`${i + 1}. ${n.symbol} (${n.kind})  ${loc}  depth=${n.depth}${via}`);
  }

  lines.push("");
  lines.push("Edges:");

  for (let i = 0; i < response.edges.length; i++) {
    const e = response.edges[i]!;
    lines.push(`${i + 1}. ${e.source} --${e.kind}--> ${e.target}`);
  }

  return { content: [{ type: "text", text: lines.join("\n") }] };
}

async function handleGetDependencies(args: unknown) {
  const parsed = GraphToolSchema.parse(args);
  ensureClient();

  const response = await state.client!.getDependencies(
    parsed.symbol,
    parsed.max_depth,
    parsed.max_nodes,
  );

  const lines = [
    `Graph: dependencies of "${response.root}"`,
    `Truncated: ${response.truncated}`,
    `Max depth: ${response.max_depth}, Max nodes: ${response.max_nodes}`,
    "",
    "Nodes:",
  ];

  for (let i = 0; i < response.nodes.length; i++) {
    const n = response.nodes[i]!;
    const loc = `${n.file_path}:${n.start_line}-${n.end_line}`;
    const via = n.via ? ` via ${n.via}` : "";
    lines.push(`${i + 1}. ${n.symbol} (${n.kind})  ${loc}  depth=${n.depth}${via}`);
  }

  lines.push("");
  lines.push("Edges:");

  for (let i = 0; i < response.edges.length; i++) {
    const e = response.edges[i]!;
    lines.push(`${i + 1}. ${e.source} --${e.kind}--> ${e.target}`);
  }

  return { content: [{ type: "text", text: lines.join("\n") }] };
}

async function handleImpactOfChange(args: unknown) {
  const parsed = GraphToolSchema.parse(args);
  ensureClient();

  const response = await state.client!.impactOfChange(
    parsed.symbol,
    parsed.max_depth,
    parsed.max_nodes,
  );

  const lines = [
    `Graph: impact of changing "${response.root}"`,
    `Truncated: ${response.truncated}`,
    `Max depth: ${response.max_depth}, Max nodes: ${response.max_nodes}`,
    "",
    "Nodes:",
  ];

  for (let i = 0; i < response.nodes.length; i++) {
    const n = response.nodes[i]!;
    const loc = `${n.file_path}:${n.start_line}-${n.end_line}`;
    const via = n.via ? ` via ${n.via}` : "";
    lines.push(`${i + 1}. ${n.symbol} (${n.kind})  ${loc}  depth=${n.depth}${via}`);
  }

  lines.push("");
  lines.push("Edges:");

  for (let i = 0; i < response.edges.length; i++) {
    const e = response.edges[i]!;
    lines.push(`${i + 1}. ${e.source} --${e.kind}--> ${e.target}`);
  }

  return { content: [{ type: "text", text: lines.join("\n") }] };
}

// ============================================================================
// Helpers
// ============================================================================

function ensureClient(): void {
  if (!state.client) {
    throw new Error("Engine not started. Call initialize first.");
  }
}

function pollJob(jobId: string): void {
  if (!state.client) return;

  const poll = async () => {
    try {
      const status = await state.client!.getIndexStatus(jobId);
      if (status.status === "completed" || status.status === "failed") {
        // Resolve any waiting promises
        const pending = state.pendingJobs.get(jobId);
        if (pending) {
          pending.resolve(status);
          state.pendingJobs.delete(jobId);
        }
        return;
      }
      // Continue polling
      setTimeout(poll, 1000);
    } catch {
      // Ignore errors, keep polling
      setTimeout(poll, 1000);
    }
  };

  poll();
}

// ============================================================================
// Initialize and run
// ============================================================================

export async function initialize(
  repo: string,
  config?: string,
  engineOptions?: {
    env?: Record<string, string>;
    onStdout?: (line: string) => void;
    onStderr?: (line: string) => void;
  },
): Promise<void> {
  if (state.engine) {
    throw new Error("Already initialized");
  }

  state.repo = repo;
  state.config = config;

  // Spawn engine
  state.engine = await spawnEngine({
    repo,
    config,
    env: engineOptions?.env,
    onStdout: engineOptions?.onStdout,
    onStderr: engineOptions?.onStderr,
  });

  // Create client
  state.client = createClientFromEngineUrl(state.engine.url, repo, config, state.engine.token);
}

export async function shutdown(): Promise<void> {
  if (state.jobPollInterval) {
    clearInterval(state.jobPollInterval);
  }
  if (state.engine) {
    killEngine(state.engine.pid);
    state.engine = undefined;
  }
  state.client = undefined;
  state.repo = undefined;
  state.config = undefined;
}

export async function run(): Promise<void> {
  const transport = new StdioServerTransport();
  await server.connect(transport);
}