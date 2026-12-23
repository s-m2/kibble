/**
 * Generated TypeScript client for Kibble Engine HTTP API.
 * Source: openapi.json (generated from FastAPI app).
 * Do not edit manually; regenerate via `make openapi` then update this file.
 */

import { z } from "zod";

// ============================================================================
// Types (mirroring openapi.json schemas)
// ============================================================================

export type JobStatus = "pending" | "running" | "completed" | "failed";

export interface Health {
  status: string;
  version: string;
}

export interface SearchRequest {
  /** Search query. */
  query: string;
  /** Number of results. @default 10 */
  k?: number;
  /** Search mode. @default "hybrid" */
  mode?: "hybrid" | "vector" | "keyword";
  path_prefix?: string | null;
  languages?: string[] | null;
  exclude_tags?: string[];
  /** Vector weight. @default 1.0 */
  vector_weight?: number;
  /** Keyword weight. @default 1.0 */
  keyword_weight?: number;
  /** Use query-shape weighting. @default false */
  shape_weighting?: boolean;
  /** Drop stopwords. @default true */
  drop_stopwords?: boolean;
  /** Expand identifiers. @default true */
  expand_identifiers?: boolean;
  /** Tag weights. @default {} */
  tag_weights?: Record<string, number>;
  /** Max hits per file. @default 3 */
  max_per_file?: number;
  /** Collapse overlapping chunks. @default true */
  collapse_overlaps?: boolean;
  /** RRF k parameter. @default 20 */
  rrf_k?: number;
  /** Refresh index first. @default true */
  fresh?: boolean;
  max_refresh_files?: number | null;
}

export interface SearchHit {
  chunk_id: number;
  path: string;
  start_line: number;
  end_line: number;
  kind: string;
  symbol: string | null;
  parent_symbol: string | null;
  language: string;
  tags: string[];
  content: string;
  score: number;
  vector_rank: number | null;
  keyword_rank: number | null;
}

export interface SearchResponse {
  query: string;
  hits: SearchHit[];
  freshness: Freshness | null;
  degraded: string[];
  query_shape: string;
  weights: { vector: number; keyword: number };
  keyword_query: string;
  timings_ms: Record<string, number>;
}

export interface Freshness {
  stale: boolean;
  checked_files: number;
  refreshed_files: number;
  removed_files: number;
  pending_files: number;
  failed_files: Array<{ path: string; reason: string }>;
  aborted: string | null;
  duration_ms: number;
}

export interface IndexRequest {
  repo: string;
  config?: string | null;
  max_files?: number | null;
}

export interface IndexJobResponse {
  id: string;
  status: JobStatus;
  repo: string;
  progress: number;
  total: number;
  created_at: number;
  started_at: number | null;
  completed_at: number | null;
  result: Freshness | null;
  error: string | null;
}

export interface IndexStatusResponse {
  jobs: IndexJobResponse[];
}

export interface GraphNode {
  symbol: string;
  kind: string;
  file_path: string;
  start_line: number;
  end_line: number;
  depth: number;
  via: string | null;
}

export interface GraphEdge {
  source: string;
  target: string;
  kind: string;
}

export interface GraphResult {
  root: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  truncated: boolean;
  max_depth: number;
  max_nodes: number;
}

// ============================================================================
// Zod schemas for runtime validation
// ============================================================================

export const SearchRequestSchema = z.object({
  query: z.string().min(1).max(1000),
  k: z.number().int().min(1).max(50).default(10),
  mode: z.enum(["hybrid", "vector", "keyword"]).default("hybrid"),
  path_prefix: z.string().nullable().optional(),
  languages: z.array(z.string()).nullable().optional(),
  exclude_tags: z.array(z.string()).default([]),
  vector_weight: z.number().min(0).max(10).default(1.0),
  keyword_weight: z.number().min(0).max(10).default(1.0),
  shape_weighting: z.boolean().default(false),
  drop_stopwords: z.boolean().default(true),
  expand_identifiers: z.boolean().default(true),
  tag_weights: z.record(z.string(), z.number()).default({}),
  max_per_file: z.number().int().min(1).max(20).default(3),
  collapse_overlaps: z.boolean().default(true),
  rrf_k: z.number().int().min(1).max(1000).default(20),
  fresh: z.boolean().default(true),
  max_refresh_files: z.number().int().nullable().optional(),
});

export const IndexRequestSchema = z.object({
  repo: z.string(),
  config: z.string().nullable().optional(),
  max_files: z.number().int().nullable().optional(),
});

// ============================================================================
// HTTP Client
// ============================================================================

export interface ClientOptions {
  /** Engine base URL, e.g. "http://127.0.0.1:12345". */
  baseUrl: string;
  /** Bearer token for engine auth. */
  token?: string;
  /** Additional headers (X-Kibble-Repo, X-Kibble-Config). */
  headers?: Record<string, string>;
  /** Timeout in ms. @default 30000 */
  timeout?: number;
}

export class KibbleApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public body: unknown,
  ) {
    super(message);
    this.name = "KibbleApiError";
  }
}

export class KibbleClient {
  private readonly baseUrl: string;
  private readonly token?: string;
  private readonly defaultHeaders: Record<string, string>;
  private readonly timeout: number;

  constructor(options: ClientOptions) {
    this.baseUrl = options.baseUrl.replace(/\/$/, "");
    this.token = options.token;
    this.timeout = options.timeout ?? 30000;
    this.defaultHeaders = {
      "Content-Type": "application/json",
      ...options.headers,
    };
  }

  private async request<T>(
    method: string,
    path: string,
    body?: unknown,
    extraHeaders?: Record<string, string>,
  ): Promise<T> {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), this.timeout);

    const headers: Record<string, string> = {
      ...this.defaultHeaders,
      ...extraHeaders,
    };
    if (this.token) {
      headers.Authorization = `Bearer ${this.token}`;
    }

    try {
      const response = await fetch(`${this.baseUrl}${path}`, {
        method,
        headers,
        body: body ? JSON.stringify(body) : undefined,
        signal: controller.signal,
      });

      clearTimeout(timeoutId);

      const responseBody = await response.json().catch(() => null);

      if (!response.ok) {
        const detail =
          responseBody &&
          typeof responseBody === "object" &&
          "detail" in responseBody &&
          typeof (responseBody as { detail: unknown }).detail === "string"
            ? `: ${(responseBody as { detail: string }).detail}`
            : "";
        throw new KibbleApiError(
          `HTTP ${response.status}: ${response.statusText}${detail}`,
          response.status,
          responseBody,
        );
      }

      return responseBody as T;
    } catch (e) {
      clearTimeout(timeoutId);
      if (e instanceof KibbleApiError) throw e;
      if (e instanceof DOMException && e.name === "AbortError") {
        throw new KibbleApiError("Request timeout", 408, null);
      }
      throw new KibbleApiError(
        `Network error: ${e instanceof Error ? e.message : String(e)}`,
        0,
        null,
      );
    }
  }

  // Health
  async health(): Promise<Health> {
    return this.request<Health>("GET", "/health");
  }

  // Search
  async search(
    req: SearchRequest,
    repo: string,
    config?: string,
  ): Promise<SearchResponse> {
    const headers: Record<string, string> = {
      "X-Kibble-Repo": repo,
    };
    if (config) headers["X-Kibble-Config"] = config;

    // Validate request
    const parsed = SearchRequestSchema.parse(req);

    return this.request<SearchResponse>("POST", "/search", parsed, headers);
  }

  // Index
  async startIndex(req: IndexRequest): Promise<IndexJobResponse> {
    const parsed = IndexRequestSchema.parse(req);
    return this.request<IndexJobResponse>("POST", "/index", parsed);
  }

  async getIndexStatus(jobId: string): Promise<IndexJobResponse> {
    return this.request<IndexJobResponse>("GET", `/index/${jobId}`);
  }

  async listIndexJobs(): Promise<IndexStatusResponse> {
    return this.request<IndexStatusResponse>("GET", "/index");
  }

  // Graph
  async findCallers(
    symbol: string,
    max_depth?: number,
    max_nodes?: number,
  ): Promise<GraphResult> {
    const params = new URLSearchParams();
    if (max_depth !== undefined) params.set("max_depth", String(max_depth));
    if (max_nodes !== undefined) params.set("max_nodes", String(max_nodes));
    const query = params.toString() ? `?${params.toString()}` : "";
    return this.request<GraphResult>("GET", `/graph/callers/${encodeURIComponent(symbol)}${query}`);
  }

  async getDependencies(
    symbol: string,
    max_depth?: number,
    max_nodes?: number,
  ): Promise<GraphResult> {
    const params = new URLSearchParams();
    if (max_depth !== undefined) params.set("max_depth", String(max_depth));
    if (max_nodes !== undefined) params.set("max_nodes", String(max_nodes));
    const query = params.toString() ? `?${params.toString()}` : "";
    return this.request<GraphResult>("GET", `/graph/dependencies/${encodeURIComponent(symbol)}${query}`);
  }

  async impactOfChange(
    symbol: string,
    max_depth?: number,
    max_nodes?: number,
  ): Promise<GraphResult> {
    const params = new URLSearchParams();
    if (max_depth !== undefined) params.set("max_depth", String(max_depth));
    if (max_nodes !== undefined) params.set("max_nodes", String(max_nodes));
    const query = params.toString() ? `?${params.toString()}` : "";
    return this.request<GraphResult>("GET", `/graph/impact/${encodeURIComponent(symbol)}${query}`);
  }
}

// ============================================================================
// Helper: create client from engine URL
// ============================================================================

export function createClientFromEngineUrl(
  engineUrl: string,
  repo: string,
  config?: string,
  token?: string,
): KibbleClient {
  return new KibbleClient({
    baseUrl: engineUrl,
    token,
    headers: {
      "X-Kibble-Repo": repo,
      ...(config ? { "X-Kibble-Config": config } : {}),
    },
  });
}