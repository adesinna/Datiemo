// T04: the pass-through in src/app/api/[...path]/route.ts, against a real HTTP server.
import { createHash, randomBytes } from "node:crypto";
import type { IncomingHttpHeaders, ServerResponse } from "node:http";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, test, vi } from "vitest";

import * as route from "@/app/api/[...path]/route";
import { closedAddress, startServer, type LocalServer } from "./local-server";

type Seen = { method?: string; url?: string; headers: IncomingHttpHeaders; body: Buffer };
type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

let api: LocalServer;
let seen: Seen[] = [];
let answer: (res: ServerResponse) => void;

beforeAll(async () => {
  api = await startServer(async (req, res) => {
    const chunks: Buffer[] = [];
    for await (const chunk of req) chunks.push(chunk as Buffer);
    seen.push({ method: req.method, url: req.url, headers: req.headers, body: Buffer.concat(chunks) });
    answer(res);
  });
});

afterAll(() => api.close());

beforeEach(() => {
  seen = [];
  answer = (res) => res.writeHead(200, { "content-type": "application/json" }).end("{}");
  vi.stubEnv("API_INTERNAL_URL", api.url);
  vi.stubEnv("CLIENT_IP_FROM_END", "1");
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

function call(method: Method, path: string, init: RequestInit = {}): Promise<Response> {
  const request = new Request(`http://app.example.test/api/${path}`, {
    method,
    duplex: "half",
    ...init,
  } as RequestInit);
  const segments = path.split("?")[0].split("/").map(decodeURIComponent);
  return route[method](request, { params: Promise.resolve({ path: segments }) });
}

describe("T04 pass-through", () => {
  test("keeps the status and the body of an error", async () => {
    const body = JSON.stringify({ error: { code: "SEAT_TAKEN", message: "Seat 4C was just taken." } });
    answer = (res) => res.writeHead(409, { "content-type": "application/json" }).end(body);

    const response = await call("POST", "rsvp", { body: "{}" });

    expect(response.status).toBe(409);
    expect(response.headers.get("content-type")).toBe("application/json");
    expect(await response.text()).toBe(body);
  });

  test.each<Method>(["GET", "POST", "PUT", "PATCH", "DELETE"])("sends %s on as the same method", async (method) => {
    await call(method, "events");
    expect(seen[0].method).toBe(method);
  });

  test("keeps the path and the query", async () => {
    await call("GET", "events/a%2Fb%20c/guests?page=2&side=bride%26groom");
    expect(seen[0].url).toBe("/api/events/a%2Fb%20c/guests?page=2&side=bride%26groom");
  });

  test("keeps an empty 204 and does not follow a redirect", async () => {
    answer = (res) => res.writeHead(204).end();
    const empty = await call("DELETE", "events/1");
    expect(empty.status).toBe(204);
    expect(await empty.text()).toBe("");

    answer = (res) => res.writeHead(303, { location: "/elsewhere" }).end();
    const redirect = await call("GET", "moved");
    expect(redirect.status).toBe(303);
    expect(redirect.headers.get("location")).toBe("/elsewhere");
    expect(seen).toHaveLength(2);
  });

  test("keeps cookies in both directions, including two Set-Cookie headers", async () => {
    const cookies = ["__session=abc; Path=/; HttpOnly; SameSite=Lax", "theme=dark; Expires=Fri, 01 Jan 2027 10:00:00 GMT"];
    answer = (res) => res.writeHead(200, { "set-cookie": cookies }).end();

    const response = await call("GET", "me", { headers: { cookie: "__session=old; other=1" } });

    expect(seen[0].headers.cookie).toBe("__session=old; other=1");
    expect(response.headers.getSetCookie()).toEqual(cookies);
  });

  test("keeps X-Invite-Token, and leaves out a header that is not on the list", async () => {
    await call("GET", "invite", { headers: { "x-invite-token": "made-up-token", "x-something-else": "no" } });
    expect(seen[0].headers["x-invite-token"]).toBe("made-up-token");
    expect(seen[0].headers).not.toHaveProperty("x-something-else");
  });

  test("drops a fake X-Client-IP", async () => {
    await call("GET", "me", {
      headers: { "x-client-ip": "6.6.6.6", "x-forwarded-for": "7.7.7.7, 203.0.113.9" },
    });
    expect(seen[0].headers["x-client-ip"]).toBe("203.0.113.9");

    await call("GET", "me", { headers: { "x-client-ip": "6.6.6.6" } });
    expect(seen[1].headers["x-client-ip"]).toBe("unknown");
  });

  test("counts the visitor's address from the end of X-Forwarded-For", async () => {
    vi.stubEnv("CLIENT_IP_FROM_END", "2");
    await call("GET", "me", { headers: { "x-forwarded-for": "7.7.7.7, 203.0.113.9, 198.51.100.4" } });
    expect(seen[0].headers["x-client-ip"]).toBe("203.0.113.9");
  });

  test("an empty CLIENT_IP_FROM_END counts as 1, so visitors are not all the same", async () => {
    vi.stubEnv("CLIENT_IP_FROM_END", "");
    await call("GET", "me", { headers: { "x-forwarded-for": "7.7.7.7, 203.0.113.9" } });
    expect(seen[0].headers["x-client-ip"]).toBe("203.0.113.9");
  });

  test("sends a 20 MB body through unchanged", async () => {
    const body = randomBytes(20 * 1024 * 1024);

    const response = await call("POST", "photos", {
      body,
      headers: { "content-type": "application/octet-stream" },
    });

    expect(response.status).toBe(200);
    expect(seen[0].headers["content-type"]).toBe("application/octet-stream");
    expect(seen[0].body.length).toBe(body.length);
    expect(sha256(seen[0].body)).toBe(sha256(body));
  });

  test("answers 503 BUSY when the API cannot be reached", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    vi.stubEnv("API_INTERNAL_URL", await closedAddress());

    const response = await call("GET", "health");

    expect(response.status).toBe(503);
    expect(await response.json()).toEqual({
      error: { code: "BUSY", message: "We can't reach the server. Please try again in a minute." },
    });
    expect(log).toHaveBeenCalledOnce();
  });

  test("answers 503 BUSY when the address of the API is missing", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.stubEnv("API_INTERNAL_URL", undefined);

    const response = await call("GET", "health");

    expect(response.status).toBe(503);
    expect((await response.json()).error.code).toBe("BUSY");
  });

  test("gives up on an API that never answers, and logs nothing private", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    const timeout = AbortSignal.timeout.bind(AbortSignal);
    vi.spyOn(AbortSignal, "timeout").mockImplementation(() => timeout(50)); // not the real minute
    answer = () => {};

    const response = await call("GET", "invite?email=zebedee", { headers: { "x-invite-token": "zebedee-token" } });

    expect(response.status).toBe(503);
    expect((await response.json()).error.code).toBe("BUSY");
    expect(log).toHaveBeenCalledOnce();
    expect(log.mock.calls.flat().every((part) => typeof part === "string")).toBe(true);
    expect(log.mock.calls.flat().join(" ")).not.toContain("zebedee");
  });
});

function sha256(data: Buffer): string {
  return createHash("sha256").update(data).digest("hex");
}
