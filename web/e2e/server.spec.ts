// The whole chain: browser, Next.js, the pass-through and FastAPI.
import { expect, test } from "@playwright/test";

for (const path of ["/", "/no-such-page"]) {
  test(`${path} has the security headers`, async ({ page }) => {
    const nonces = [];
    for (let visit = 0; visit < 2; visit++) {
      const headers = (await page.goto(path))!.headers();
      expect(headers["content-security-policy"]).toContain("frame-ancestors 'none'");
      expect(headers["referrer-policy"]).toBe("no-referrer");
      expect(headers["x-content-type-options"]).toBe("nosniff");
      expect(headers["x-robots-tag"]).toBe("noindex, nofollow");
      nonces.push(/'nonce-([^']+)'/.exec(headers["content-security-policy"])?.[1]);
    }
    expect(nonces[0]).toBeTruthy();
    expect(nonces[1]).not.toBe(nonces[0]);
  });
}

test("API errors keep their shape all the way to the phone (R15)", async ({ request }) => {
  const cases = [
    { answer: await request.get("/api/no-such-thing"), status: 404, code: "NOT_FOUND" },
    { answer: await request.get("/api/%E5%BC%A0%20%F0%9F%8E%89?email=zebedee"), status: 404, code: "NOT_FOUND" },
    { answer: await request.get("/api/x/..%2F..%2Fopenapi.json"), status: 404, code: "NOT_FOUND" },
    { answer: await request.delete("/api/health"), status: 405, code: "METHOD_NOT_ALLOWED" },
    // Bigger than the 10 MB at which Next.js cuts a body when proxy.ts covers /api.
    {
      answer: await request.post("/api/health", { data: Buffer.alloc(12 * 1024 * 1024) }),
      status: 405,
      code: "METHOD_NOT_ALLOWED",
    },
  ];
  for (const { answer, status, code } of cases) {
    expect(answer.status(), answer.url()).toBe(status);
    expect(answer.headers()["content-type"]).toBe("application/json");
    expect(answer.headers()["x-request-id"]).toMatch(/^[0-9a-f]{32}$/);
    const { error } = await answer.json();
    expect(error.code).toBe(code);
    expect(JSON.stringify(error)).not.toContain("zebedee");
  }
});

test("pressing Check again with no signal keeps the page", async ({ page, context }) => {
  await page.goto("/");
  const button = page.getByRole("button", { name: "Check again" });
  // Wait until the page's scripts have started, as in home.spec.ts.
  await expect(async () => {
    const asked = page.waitForRequest((request) => request.url().includes("_rsc"), { timeout: 1000 });
    await button.tap();
    await asked;
  }).toPass();
  await expect(button).toBeEnabled();

  await context.setOffline(true);
  const failed = page.waitForEvent("requestfailed");
  await button.tap();
  await failed;

  // The button must come back, on our own page and not on the browser's error page.
  await expect(button).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const problem = page.getByText("We can't reach Datiemo");
  await expect(problem).toBeVisible();
  await expect(button).toBeEnabled();

  await context.setOffline(false);
  await button.tap();
  await expect(problem).toBeHidden();
});
