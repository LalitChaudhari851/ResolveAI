import { defineConfig } from "@playwright/test";
import { randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
for (const role of ["CUSTOMER", "SUPPORT", "MANAGER", "ADMINISTRATOR"]) {
  process.env["QA_" + role] ??= randomBytes(28).toString("hex");
}
const chrome = "C:/Program Files/Google/Chrome/Application/chrome.exe";
export default defineConfig({
  testDir: "tests",
  workers: 1,
  timeout: 480000,
  expect: { timeout: 30000 },
  retries: 0,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:5193",
    viewport: { width: 1440, height: 900 },
    launchOptions: {
      executablePath: existsSync(chrome)
        ? chrome
        : "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
      args: [
        "--disable-background-networking",
        "--disable-sync",
        "--no-first-run",
      ],
    },
    trace: "off",
    video: "off",
    screenshot: "off",
  },
  webServer: [
    {
      command: ".venv\\Scripts\\python.exe -m scripts.dashboard_test",
      cwd: "..",
      url: "http://127.0.0.1:8193/ready",
      timeout: 150000,
      stderr: "ignore",
    },
    {
      command: "npm run dev -- --port 5193",
      env: { RESOLVE_API_PORT: "8193" },
      url: "http://127.0.0.1:5193",
      timeout: 90000,
    },
  ],
});
