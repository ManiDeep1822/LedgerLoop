import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/e2e",
  workers: 1,
  timeout: 30000,
  use: {
    baseURL: "http://127.0.0.1:5173",
    headless: true,
    channel: "msedge",
    launchOptions: {
      args: ["--disable-gpu"],
    },
  },
});
