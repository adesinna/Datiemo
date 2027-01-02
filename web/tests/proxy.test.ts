import { unstable_doesMiddlewareMatch as proxyRunsOn } from "next/experimental/testing/server";
import { NextRequest } from "next/server";
import { describe, expect, test } from "vitest";

import { config, proxy } from "@/proxy";

describe("the proxy matcher", () => {
  // If it ever covered /api, Next.js would cut every upload at 10 MB without an error.
  test.each(["/api/health", "/api/events/1/photos", "/api/a/b/c?x=1", "/_next/static/chunks/main.js"])(
    "leaves out %s",
    (url) => {
      expect(proxyRunsOn({ config, nextConfig: {}, url })).toBe(false);
    },
  );

  test.each(["/", "/login", "/events/1/seats", "/i"])("covers the page %s", (url) => {
    expect(proxyRunsOn({ config, nextConfig: {}, url })).toBe(true);
  });
});

describe("the security headers", () => {
  const visit = () => proxy(new NextRequest("http://app.example.test/"));

  test("are on the answer, with the same policy sent to the page", () => {
    const { headers } = visit();
    const policy = headers.get("content-security-policy");

    expect(policy).toContain("default-src 'self'");
    expect(policy).toContain("frame-ancestors 'none'");
    expect(policy).not.toContain("'unsafe-eval'");
    expect(headers.get("referrer-policy")).toBe("no-referrer");
    expect(headers.get("x-content-type-options")).toBe("nosniff");
    expect(headers.get("x-robots-tag")).toBe("noindex, nofollow");
    expect(headers.get("x-middleware-request-content-security-policy")).toBe(policy);
  });

  test("let only our own scripts run, and never inline ones", () => {
    const policy = visit().headers.get("content-security-policy") ?? "";
    const rules = new Map(policy.split("; ").map((rule) => [rule.split(" ")[0], rule.split(" ").slice(1)]));
    const scripts = (rules.get("script-src") ?? []).map((source) => source.replace(/^'nonce-.+'$/, "'nonce'"));
    expect(scripts).toEqual(["'self'", "'nonce'", "'strict-dynamic'", "'wasm-unsafe-eval'"]);
    expect(rules.get("object-src")).toEqual(["'none'"]);
    expect(rules.get("base-uri")).toEqual(["'self'"]);
    expect(rules.get("form-action")).toEqual(["'self'"]);
  });

  test("use a new nonce for each visit", () => {
    const nonce = () => /'nonce-([^']+)'/.exec(visit().headers.get("content-security-policy") ?? "")?.[1];
    const first = nonce();
    expect(first).toBeTruthy();
    expect(nonce()).not.toBe(first);
  });
});
