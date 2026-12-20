/** End-to-end tests against the real app, run on your machine (not in CI: they need the
 *  databases, demo passwords and two Groq requests).
 *
 *      docker compose up -d --wait      (in the project root)
 *      npm run e2e                      (in apps/web)
 */

import { defineConfig } from "@playwright/test";

// Other ports let the tests run next to a dev session that is already open (for example
// E2E_API_PORT=8100 E2E_WEB_PORT=5273 npm run e2e).
const apiPort = Number(process.env.E2E_API_PORT ?? 8000);
const webPort = Number(process.env.E2E_WEB_PORT ?? 5173);

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  workers: 1,
  reporter: "list",
  // Use the Edge browser already installed on Windows instead of downloading one.
  use: { baseURL: `http://127.0.0.1:${webPort}`, channel: "msedge", viewport: { width: 1366, height: 850 } },
  webServer: [
    {
      command: `uv run uvicorn tracevault.api.main:create --factory --port ${apiPort}`,
      cwd: "../api",
      url: `http://127.0.0.1:${apiPort}/api/health`,
      reuseExistingServer: true,
      timeout: 120_000,
    },
    {
      command: "npm run dev",
      url: `http://127.0.0.1:${webPort}`,
      reuseExistingServer: true,
      env: { API_PORT: String(apiPort), WEB_PORT: String(webPort) },
    },
  ],
});
