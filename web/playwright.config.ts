import { defineConfig, devices } from "@playwright/test";

import { GATEWAY } from "./tests/support/gateway.ts";

const laptop = { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } };
const iPhone = devices["iPhone 15"];

export default defineConfig({
  testDir: "tests",
  // All tests share one database, which each one empties first.
  workers: 1,
  // With one worker, this only lets --shard split a file, so that the parts take about as long.
  fullyParallel: true,
  forbidOnly: true,
  timeout: 15_000,
  reporter: "list",
  globalSetup: "./tests/support/coverage-start.ts",
  globalTeardown: "./tests/support/coverage-report.ts",
  use: {
    baseURL: GATEWAY.url,
    // Far from the owner's time zone, so a time shown on the device's clock fails its test.
    timezoneId: "Pacific/Auckland",
  },
  projects: [
    { name: "no-browser", testMatch: "without-browser.spec.ts" },
    { name: "laptop", use: laptop, testIgnore: "without-browser.spec.ts" },
    {
      name: "iphone",
      use: { ...iPhone, browserName: "chromium" },
      testIgnore: "without-browser.spec.ts",
    },
    // Safari's own engine. CI has it; `npx playwright install webkit` adds it to a computer.
    ...(process.env.SAFARI === "1"
      ? [{ name: "iphone-safari", use: iPhone, testIgnore: "without-browser.spec.ts" }]
      : []),
  ],
  webServer: {
    command: "uv run python -m tests.web_gateway",
    cwd: "..",
    url: `${GATEWAY.url}/readyz`,
    env: { PORT: GATEWAY.port.toString() },
    gracefulShutdown: { signal: "SIGTERM", timeout: 5000 },
  },
});
