import { expect, test } from "@playwright/test";

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(colorScheme, () => {
    test.use({ colorScheme });

    test("the home page says everything is working, with no errors", async ({ page }) => {
      // A blocked script or style (section 10.6) shows up here as a console error.
      const problems: string[] = [];
      page.on("console", (message) => {
        if (message.type() === "error") problems.push(message.text());
      });
      page.on("pageerror", (error) => problems.push(error.message));

      await page.goto("/");

      await expect(page.getByRole("heading", { name: "Everything is working" })).toBeVisible();
      await expect(page.getByRole("listitem").filter({ hasText: "API" })).toContainText("Working");
      await expect(page.getByRole("listitem").filter({ hasText: "Database" })).toContainText("Working");
      expect(problems).toEqual([]);
    });
  });
}

test("the page fits a narrow phone", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Everything is working" })).toBeVisible();
  const extra = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(extra).toBe(0);
});

test("Check again asks the server again", async ({ page }) => {
  await page.goto("/");
  const button = page.getByRole("button", { name: "Check again" });
  // The button works only once the page's scripts have started, so press until it does.
  await expect(async () => {
    const asked = page.waitForRequest((request) => request.url().includes("_rsc"), { timeout: 1000 });
    await button.tap();
    await asked;
  }).toPass();
  await expect(page.getByRole("heading", { name: "Everything is working" })).toBeVisible();
  await expect(button).toBeEnabled();
});
