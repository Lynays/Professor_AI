import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("**/api/settings", route => route.fulfill({
    json: { success: true, provider: "ollama", model_name: "classroom-model" },
  }));
  await page.route("**/api/lecture-library?*", route => route.fulfill({
    json: { items: [], next_cursor: null, counts: { active: 0, archived: 0, trash: 0 } },
  }));
  await page.route("**/api/history/pdfs", route => route.fulfill({ json: [] }));
});

for (const viewport of [{ width: 1366, height: 768 }, { width: 390, height: 844 }]) {
  test(`学习输入栏收起后保留草稿与教材，新建会话时重新展开 · ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.goto("/lecture");
    const mode = page.getByRole("combobox", { name: "授课方式" });
    const topic = page.getByRole("textbox", { name: "学习主题" });
    const file = page.getByLabel("选择 PDF 教材");
    const collapse = page.getByRole("button", { name: "收起输入栏" });
    const expand = page.getByRole("button", { name: "展开输入栏" });
    const panel = page.locator(".lectureInputWrapper");
    const reader = page.locator(".viewerArea");

    await mode.selectOption("");
    await topic.fill("用例子讲解二分查找");
    await file.setInputFiles("e2e/fixtures/sorting.pdf");
    const expandedHeight = await panel.evaluate(el => el.clientHeight);
    const readingHeight = await reader.evaluate(el => el.clientHeight);
    await collapse.click();
    await expect(expand).toHaveAttribute("aria-expanded", "false");
    await expect(expand).toBeInViewport({ ratio: 1 });
    await expect(topic).toBeHidden();
    await expect(mode).toBeHidden();
    await expect(page.getByRole("button", { name: "生成课程" })).toBeHidden();
    expect(await panel.evaluate(el => el.clientHeight)).toBeLessThan(expandedHeight);
    if (viewport.width > 1100) {
      expect(await reader.evaluate(el => el.clientHeight)).toBeGreaterThan(readingHeight);
    }

    await expand.press("Enter");
    await expect(collapse).toHaveAttribute("aria-expanded", "true");
    await expect(mode).toHaveValue("");
    await expect(topic).toHaveValue("用例子讲解二分查找");
    await expect(file).toHaveValue(/sorting\.pdf$/);

    await collapse.press("Space");
    await page.getByRole("button", { name: "新建会话" }).click();
    await expect(topic).toBeFocused();
    await expect(topic).toHaveValue("");
    await expect(file).toHaveValue("");
  });
}
