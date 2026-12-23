import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import {
  killEngine,
  parseListeningHandshake,
  resolveEngineCommand,
  spawnEngine,
} from "../src/launcher.js";
import { ENGINE_VERSION } from "../src/version.js";

describe("resolveEngineCommand", () => {
  it("defaults to uvx with the exact matching engine version", () => {
    expect(resolveEngineCommand({})).toEqual({
      command: "uvx",
      args: ["--from", `kibble-engine==${ENGINE_VERSION}`, "kibble-engine", "serve"],
    });
  });

  it("honours the dev override", () => {
    const cmd = resolveEngineCommand({
      KIBBLE_ENGINE_CMD: "uv run --project ../engine kibble-engine serve",
    });
    expect(cmd.command).toBe("uv");
    expect(cmd.args).toEqual(["run", "--project", "../engine", "kibble-engine", "serve"]);
  });

  it("ignores a blank override", () => {
    expect(resolveEngineCommand({ KIBBLE_ENGINE_CMD: "   " }).command).toBe("uvx");
  });
});

describe("parseListeningHandshake", () => {
  it("parses Python json.dumps output with spaces after colons", () => {
    expect(
      parseListeningHandshake('{"event": "listening", "host": "127.0.0.1", "port": 41589}'),
    ).toEqual({ port: 41589 });
  });

  it("parses compact JSON output without spaces", () => {
    expect(parseListeningHandshake('{"event":"listening","port":12345}')).toEqual({ port: 12345 });
  });

  it("returns null for non-listening or non-JSON lines", () => {
    expect(parseListeningHandshake("")).toBeNull();
    expect(parseListeningHandshake("starting up...")).toBeNull();
    expect(parseListeningHandshake('{"event": "ready"}')).toBeNull();
  });
});

describe("spawnEngine", () => {
  it("completes handshake with spaced JSON and bearer token auth", async () => {
    const dir = mkdtempSync(join(tmpdir(), "kibble-launcher-test-"));
    const scriptPath = join(dir, "fake-engine.mjs");
    writeFileSync(
      scriptPath,
      `
import http from "node:http";
const args = process.argv.slice(2);
if (args.includes("--no-auth")) {
  console.error("unexpected --no-auth flag");
  process.exit(2);
}
const portIdx = args.indexOf("--port");
const port = Number(args[portIdx + 1]);
const token = process.env.KIBBLE_TOKEN;
const server = http.createServer((req, res) => {
  if (req.url === "/health" && req.headers.authorization === "Bearer " + token) {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ status: "ok", version: "test" }));
    return;
  }
  res.writeHead(401);
  res.end();
});
server.listen(port, "127.0.0.1", () => {
  process.stdout.write(JSON.stringify({ event: "listening", host: "127.0.0.1", port }, null, 0).replace(/:/g, ": ") + "\\n");
});
`,
    );

    let info: Awaited<ReturnType<typeof spawnEngine>> | undefined;
    try {
      info = await spawnEngine({
        repo: dir,
        env: { KIBBLE_ENGINE_CMD: `${process.execPath} ${scriptPath}` },
      });
      expect(info.url).toMatch(/^http:\/\/127\.0\.0\.1:\d+$/);
      expect(info.token).toHaveLength(64);
      expect(info.pid).toBeGreaterThan(0);
    } finally {
      if (info) killEngine(info.pid);
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("rejects clearly when the engine binary cannot be spawned", async () => {
    const dir = mkdtempSync(join(tmpdir(), "kibble-launcher-missing-"));
    try {
      await expect(
        spawnEngine({
          repo: dir,
          env: { KIBBLE_ENGINE_CMD: "/nonexistent/kibble-missing-binary" },
        }),
      ).rejects.toThrow(/Failed to spawn engine/);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
});
