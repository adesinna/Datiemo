import { defineConfig, devices } from "@playwright/test";

// Runs against an app that is already running. Start it with: docker compose up --build
export default defineConfig({
  testDir: "./e2e",
  forbidOnly: Boolean(process.env.CI),
  reporter: "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "iPhone", use: devices["iPhone 15"] },
    { name: "Android", use: devices["Pixel 7"] },
  ],
});
