import type { ServerResponse } from "node:http";
import { renderToStaticMarkup } from "react-dom/server";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, test, vi } from "vitest";

import { HealthStatus } from "@/components/health-status";
import { checkHealth } from "@/lib/health";
import { closedAddress, startServer, type LocalServer } from "./local-server";

let api: LocalServer;
let answer: (res: ServerResponse) => void;
let asked: string | undefined;

beforeAll(async () => {
  api = await startServer((req, res) => {
    asked = req.url;
    answer(res);
  });
});
afterAll(() => api.close());
beforeEach(() => {
  vi.stubEnv("API_INTERNAL_URL", api.url);
  vi.spyOn(console, "error").mockImplementation(() => {});
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

function reply(status: number, body: string) {
  answer = (res) => res.writeHead(status, { "content-type": "application/json" }).end(body);
}

describe("checkHealth", () => {
  test("both parts work", async () => {
    reply(200, '{"status":"ok","database":"ok"}');
    expect(await checkHealth()).toEqual({ api: "working", database: "working" });
    expect(asked).toBe("/api/health");
  });

  test("only the database is down", async () => {
    reply(503, '{"error":{"code":"BUSY","message":"The database is not answering."}}');
    expect(await checkHealth()).toEqual({ api: "working", database: "down" });
  });

  test.each([
    [500, '{"error":{"code":"INTERNAL","message":"Something went wrong."}}'],
    [503, "<html>not our answer</html>"],
    [200, "{}"],
    [200, "null"],
  ])("does not claim anything works after %i %s", async (status, body) => {
    reply(status, body);
    expect(await checkHealth()).toEqual({ api: "down", database: "unknown" });
  });

  test("the API cannot be reached", async () => {
    vi.stubEnv("API_INTERNAL_URL", await closedAddress());
    expect(await checkHealth()).toEqual({ api: "down", database: "unknown" });
  });

  test("the API never answers", async () => {
    const timeout = AbortSignal.timeout.bind(AbortSignal);
    vi.spyOn(AbortSignal, "timeout").mockImplementation(() => timeout(50)); // not the real 8 seconds
    answer = () => {};
    expect(await checkHealth()).toEqual({ api: "down", database: "unknown" });
  });

  test("the address of the API is missing", async () => {
    vi.stubEnv("API_INTERNAL_URL", undefined);
    expect(await checkHealth()).toEqual({ api: "down", database: "unknown" });
  });
});

describe("HealthStatus", () => {
  const show = (health: Parameters<typeof HealthStatus>[0]["health"]) =>
    renderToStaticMarkup(<HealthStatus health={health} />);

  test("says what is working and what is not", () => {
    expect(show({ api: "working", database: "working" })).toContain("Everything is working");
    expect(show({ api: "working", database: "down" })).toContain("The database is not answering");
    expect(show({ api: "down", database: "unknown" })).toContain("reach the server");
    expect(show(null)).toContain("Checking");
  });

  test("never says a part works when it does not", () => {
    expect(show({ api: "down", database: "unknown" })).not.toContain("Working");
    expect(show(null)).not.toContain("Working");
  });
});
