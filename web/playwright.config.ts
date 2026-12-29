import { defineConfig, devices } from "@playwright/test";

const base = process.env.BASE_PATH ?? "";

export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: process.env.CI ? "github" : "list",
  use: { baseURL: `http://localhost:4175${base}/`, trace: "retain-on-failure" },
  projects: [
    { name: "phone", use: { ...devices["Pixel 7"] } },
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1360, height: 900 } } },
  ],
  webServer: {
    command: `rm -rf .e2e && mkdir -p ".e2e${base}" && cp -r out/. ".e2e${base}/" && python3 -m http.server 4175 -d .e2e`,
    url: `http://localhost:4175${base}/`,
    stdout: "ignore",
    stderr: "ignore",
  },
});
