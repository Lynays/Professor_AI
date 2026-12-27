// Driven by tests/part11_browser.py. Only the isolated test API is proxied.
import { chromium, expect } from "@playwright/test";
import react from "@vitejs/plugin-react";
import { createServer } from "vite";

const [port, course, chat, section] = process.argv.slice(2).map(Number);
const vite = await createServer({
  configFile: false, envFile: false, plugins: [react()], logLevel: "error",
  server: { host: "127.0.0.1", port: 0, proxy: { "/api": `http://127.0.0.1:${port}` } },
});
await vite.listen();
let browser;
try {
  browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL });
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  await page.addInitScript(id => {
    if (window === window.top) sessionStorage.setItem("professorai-selection",
      JSON.stringify({ state: { currentLectureId: id }, version: 0 }));
  }, course);
  await page.goto(vite.resolvedUrls.local[0] + "lecture");
  const card = page.locator(".aiBubble .interactiveVisualCard").first();
  await expect(card).toBeVisible();
  await page.reload();
  const frame = card.frameLocator("iframe");
  await frame.getByRole("button", { name: "下一步" }).click();
  await expect(frame.locator("#mArray")).toHaveText("[2, 4, 5]");
  const cite = card.getByRole("button", { name: "解释当前结果" });
  if (section === 0) {
    await expect(cite).toHaveCount(0);
  } else {
    await cite.click();
    const input = page.getByRole("textbox", { name: "课程问题" });
    await input.fill("为什么交换？");
    const sent = page.waitForResponse(r => r.request().method() === "POST" && r.url().endsWith("/api/chat"));
    await input.press("Enter");
    const response = await sent;
    expect(response.request().postDataJSON()).toMatchObject({
      lecture_id: course, section_id: section, visual_context: {
        source: { kind: "assistant", chat_id: chat },
        state: { params: { array: [2, 4, 5] }, metrics: { step: 2 } },
      },
    });
    expect(response.status()).toBe(200);
    expect((await response.json()).section_id).toBe(section);
  }
} finally {
  await browser?.close();
  await vite.close();
}
