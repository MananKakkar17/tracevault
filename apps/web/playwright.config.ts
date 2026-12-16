/** End-to-end tests against the real app, run on your machine (not in CI: they need the
 *  databases, demo passwords and two Groq requests).
 *
 *      docker compose up -d --wait      (in the project root)
 *      npm run e2e                      (in apps/web)
 */

import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  workers: 1,
  reporter: "list",
  // Use the Edge browser already installed on Windows instead of downloading one.
  use: { baseURL: "http://127.0.0.1:5173", channel: "msedge", viewport: { width: 1366, height: 850 } },
  webServer: [
    {
      command: "uv run uvicorn tracevault.api.main:create --factory --port 8000",
      cwd: "../api",
      url: "http://127.0.0.1:8000/api/health",
      reuseExistingServer: true,
      timeout: 120_000,
    },
    { command: "npm run dev", url: "http://127.0.0.1:5173", reuseExistingServer: true },
  ],
});
