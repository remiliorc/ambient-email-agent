import os from "node:os";
import path from "node:path";

import { defineConfig, devices } from "@playwright/test";

// Starts the Python API (DEMO_MODE=1, throwaway data folder) and the built Next.js app.
// Build the web app first: `npm run build`. Python deps: `pip install -r ../api/requirements.txt`.
const API_PORT = Number(process.env.E2E_API_PORT ?? 8100);
const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 3100);
const PYTHON = process.env.PYTHON ?? "python";
const DATA_DIR = path.join(os.tmpdir(), "email-agent-e2e");
// Use a preinstalled Chromium when the Playwright download is not possible
const executablePath = process.env.PW_CHROMIUM_EXECUTABLE || undefined;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  timeout: 60_000,
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], launchOptions: { executablePath } } }],
  webServer: [
    {
      command: `${PYTHON} -m uvicorn api.main:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: "..",
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      env: { DEMO_MODE: "1", AGENT_DATA_DIR: DATA_DIR, RATE_LIMIT_PER_MINUTE: "100000" },
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: "npm run start:standalone",
      url: `http://127.0.0.1:${WEB_PORT}/inbox`,
      env: { API_URL: `http://127.0.0.1:${API_PORT}`, PORT: String(WEB_PORT), HOSTNAME: "127.0.0.1" },
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
});
