import { existsSync } from "node:fs";
import { chromium, defineConfig } from "@playwright/test";

const localChrome = process.platform === "darwin" &&
  existsSync("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome");

export default defineConfig({
  testDir: "./e2e",
  use: {
    // Exercise the same insecure HTTP context as a classroom LAN without exposing a LAN port.
    baseURL: "http://classroom.test:4187",
    launchOptions: {args: ["--host-resolver-rules=MAP classroom.test 127.0.0.1", "--no-proxy-server"]},
    channel: process.env.PLAYWRIGHT_CHANNEL ?? (localChrome && !existsSync(chromium.executablePath()) ? "chrome" : undefined),
    trace: "retain-on-failure",
    viewport: { width: 1400, height: 900 },
  },
  webServer: {
    env: {__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS: "classroom.test"},
    command: "npm run dev -- --host 127.0.0.1 --port 4187 --strictPort",
    url: "http://127.0.0.1:4187",
  },
});
