import { VERSION } from "./version.js";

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
    args: ["--from", `kibble-engine==${VERSION}`, "kibble-engine", "serve"],
  };
}

/**
 * Pick a free port on 127.0.0.1.
 */
export function pickFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    // Use a simpler approach: create a server on port 0, get the port, then stop
    // Use `any` to bypass type issues with Bun.listen options
    const server = Bun.listen({
      port: 0,
      fetch: () => new Response("ok"),
    } as any);
    const port = server.port;
    server.stop();
    resolve(port);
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
  const { repo, config, env = process.env, onStdout, onStderr } = options;

  // Generate session token and pick port
  const token = generateToken();
  const port = await pickFreePort();
  const url = `http://127.0.0.1:${port}`;

  // Build engine command
  const { command, args } = resolveEngineCommand(env);
  const fullArgs = [
    ...args,
    "--port",
    String(port),
    "--no-auth", // we handle auth via token
  ];

  // Prepare environment
  const childEnv = {
    ...env,
    KIBBLE_TOKEN: token,
    // Ensure repo is set for the engine process if it needs it
    KIBBLE_REPO: repo,
    ...(config ? { KIBBLE_CONFIG: config } : {}),
  };

  // Spawn child process
  const proc = Bun.spawn({
    cmd: [command, ...fullArgs],
    env: childEnv,
    stdout: "pipe",
    stderr: "pipe",
    cwd: repo,
  });

  // Capture stdout (handshake line) and stderr
  const stdoutReader = proc.stdout.getReader();
  const stderrReader = proc.stderr.getReader();

  // Read stdout for handshake
  let handshakeLine = "";
  for await (const chunk of readLines(stdoutReader)) {
    onStdout?.(chunk);
    handshakeLine += chunk;
    if (chunk.includes('"event":"listening"')) break;
  }

  // Parse handshake (engine prints JSON on stdout)
  let actualPort = port;
  try {
    const handshake = JSON.parse(handshakeLine.trim());
    if (handshake.port) actualPort = handshake.port;
  } catch {
    // Ignore parse errors, use picked port
  }

  const actualUrl = `http://127.0.0.1:${actualPort}`;

  // Capture stderr in background
  (async () => {
    for await (const chunk of readLines(stderrReader)) {
      onStderr?.(chunk);
    }
  })();

  // Wait for health
  await waitForHealthy(actualUrl, token);

  // Orphan protection: kill engine when parent exits
  const cleanup = () => {
    try {
      proc.kill("SIGTERM");
    } catch {
      // Ignore
    }
  };
  process.on("exit", cleanup);
  process.on("SIGINT", cleanup);
  process.on("SIGTERM", cleanup);

  return {
    url: actualUrl,
    token,
    pid: proc.pid,
  };
}

/**
 * Read lines from a ReadableStream.
 */
async function* readLines(reader: ReadableStreamDefaultReader<Uint8Array>) {
  let buffer = "";
  const decoder = new TextDecoder();
  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      if (buffer) yield buffer;
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      yield line;
    }
  }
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