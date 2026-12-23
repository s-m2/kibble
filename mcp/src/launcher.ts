import { ENGINE_VERSION } from "./version.js";
import { createServer } from "http";
import { spawn } from "child_process";

export interface EngineCommand {
  command: string;
  args: string[];
}

export interface EngineInfo {
  url: string;
  token: string;
  pid: number;
}

/**
 * Resolve how to start the engine sidecar.
 *
 * Dev override: KIBBLE_ENGINE_CMD runs the working-tree engine so you never
 * need to publish to test. Otherwise run the exact matching engine version
 * through uvx. (Whitespace splitting is deliberate and simple: the override
 * is a developer convenience, not a shell.)
 */
export function resolveEngineCommand(
  env: Record<string, string | undefined> = process.env,
): EngineCommand {
  const override = env["KIBBLE_ENGINE_CMD"]?.trim();
  if (override) {
    const [command, ...args] = override.split(/\s+/);
    if (command) return { command, args };
  }
  return {
    command: "uvx",
    args: ["--from", `kibble-engine==${ENGINE_VERSION}`, "kibble-engine", "serve"],
  };
}

/**
 * Pick a free port on 127.0.0.1.
 */
export function pickFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer(() => {});
    server.unref();
    server.listen(0, "127.0.0.1", () => {
      const port = (server.address() as { port: number }).port;
      server.close(() => resolve(port));
    });
    server.on("error", reject);
  });
}

/**
 * Generate a cryptographically random session token.
 */
export function generateToken(): string {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Wait for the engine to become healthy by polling /health.
 */
export async function waitForHealthy(
  url: string,
  token: string,
  options: {
    timeoutMs?: number;
    intervalMs?: number;
  } = {},
): Promise<void> {
  const { timeoutMs = 30000, intervalMs = 200 } = options;
  const deadline = Date.now() + timeoutMs;
  let lastError: Error | null = null;

  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${url}/health`, {
        headers: { Authorization: `Bearer ${token}` },
        signal: AbortSignal.timeout(intervalMs),
      });
      if (response.ok) {
        const data = await response.json();
        if (data.status === "ok") return;
        lastError = new Error(`Health check returned status: ${data.status}`);
      } else {
        lastError = new Error(`Health check HTTP ${response.status}`);
      }
    } catch (e) {
      lastError = e instanceof Error ? e : new Error(String(e));
    }
    await new Promise((r) => setTimeout(r, intervalMs));
  }

  throw new Error(
    `Engine did not become healthy within ${timeoutMs}ms: ${lastError?.message}`,
  );
}

/**
 * Parse a stdout line from the engine and return handshake info if it is the listening event.
 */
export function parseListeningHandshake(line: string): { port?: number } | null {
  const trimmed = line.trim();
  if (!trimmed) return null;
  try {
    const parsed = JSON.parse(trimmed) as unknown;
    if (
      typeof parsed === "object" &&
      parsed !== null &&
      (parsed as { event?: unknown }).event === "listening"
    ) {
      const port = (parsed as { port?: unknown }).port;
      return typeof port === "number" ? { port } : {};
    }
  } catch {
    return null;
  }
  return null;
}

/**
 * Spawn the engine process and return info needed to connect.
 *
 * Handles:
 * - Free port selection
 * - Session token generation
 * - Health polling with timeout
 * - stderr capture for diagnostics
 * - Orphan-safe cleanup (process killed on parent exit)
 */
export async function spawnEngine(
  options: {
    repo: string;
    config?: string;
    env?: Record<string, string>;
    onStdout?: (line: string) => void;
    onStderr?: (line: string) => void;
  },
): Promise<EngineInfo> {
  const { repo, config, onStdout, onStderr } = options;
  const env = options.env ? { ...process.env, ...options.env } : process.env;

  const token = generateToken();
  const port = await pickFreePort();

  const { command, args } = resolveEngineCommand(env);
  const fullArgs = [
    ...args,
    "--port",
    String(port),
  ];

  const childEnv = {
    ...env,
    KIBBLE_TOKEN: token,
    KIBBLE_REPO: repo,
    ...(config ? { KIBBLE_CONFIG: config } : {}),
  };

  const proc = spawn(command, fullArgs, {
    env: childEnv,
    stdio: ["pipe", "pipe", "pipe"],
    cwd: repo,
  });

  let spawnError: Error | null = null;
  proc.on("error", (err) => {
    spawnError = err;
  });

  const cleanup = () => {
    try {
      proc.kill("SIGTERM");
    } catch {
      return;
    }
  };
  process.on("exit", cleanup);
  process.on("SIGINT", cleanup);
  process.on("SIGTERM", cleanup);

  const stdoutStream = proc.stdout!;
  const stderrStream = proc.stderr!;

  const stderrTail: string[] = [];
  const stderrDone = (async () => {
    for await (const chunk of readLines(stderrStream)) {
      if (stderrTail.length >= 20) stderrTail.shift();
      stderrTail.push(chunk);
      onStderr?.(chunk);
    }
  })();

  let handshake: { port?: number } | null = null;
  for await (const chunk of readLines(stdoutStream)) {
    onStdout?.(chunk);
    const parsed = parseListeningHandshake(chunk);
    if (parsed) {
      handshake = parsed;
      break;
    }
  }

  if (!handshake) {
    await stderrDone;
    cleanup();
    if (spawnError) {
      throw new Error(`Failed to spawn engine (${command}): ${(spawnError as Error).message}`);
    }
    const detail = stderrTail.length ? `: ${stderrTail.join(" | ")}` : "";
    throw new Error(`Engine exited before emitting listening handshake${detail}`);
  }

  const actualPort = handshake.port ?? port;
  const actualUrl = `http://127.0.0.1:${actualPort}`;

  try {
    await waitForHealthy(actualUrl, token);
  } catch (e) {
    cleanup();
    throw e;
  }

  return {
    url: actualUrl,
    token,
    pid: proc.pid ?? 0,
  };
}

/**
 * Read lines from a Node.js Readable stream.
 */
async function* readLines(stream: NodeJS.ReadableStream) {
  let buffer = "";
  const decoder = new TextDecoder();
  for await (const chunk of stream) {
    buffer += decoder.decode(chunk as Uint8Array, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      yield line;
    }
  }
  if (buffer) yield buffer;
}

/**
 * Kill an engine process by PID.
 */
export function killEngine(pid: number): void {
  try {
    process.kill(pid, "SIGTERM");
  } catch {
    // Ignore
  }
}