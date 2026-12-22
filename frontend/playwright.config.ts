import { defineConfig, devices } from "@playwright/test";

// Click-through tests against a running Backroom that has the demo company loaded:
//   docker compose run --rm web demo   (or: python -m backroom.demo)
//   E2E_BASE_URL=http://127.0.0.1:8080 npm run e2e
export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:8080",
    timezoneId: "Asia/Manila",
    locale: "en-PH",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1440, height: 900 },
        launchOptions: process.env.CHROMIUM_PATH
          ? { executablePath: process.env.CHROMIUM_PATH, args: (process.env.CHROMIUM_ARGS ?? "").split(" ").filter(Boolean) }
          : {},
      },
    },
  ],
});
