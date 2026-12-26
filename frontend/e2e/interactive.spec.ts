import { readFileSync } from "node:fs";
import type { VisualBlock } from "../src/components/interactive/visualContext";
import type { ChatResult, AskRequest } from "../src/api/chat";
import type { Section } from "../src/api/lecture";
import { expect, test, type Page } from "@playwright/test";

const visual = [
  "~~~interactive-visual",
  "<!-- title: 半宽实验 -->",
  '<input aria-label="半宽" type="range" value="35"><output>35</output>',
  "<script>document.querySelector('input').oninput = e => document.querySelector('output').value = e.target.value</script>",
  "~~~",
].join("\n");

const ellipse = '~~~interactive-block\n{"type":"experiment","template":"ellipse-rectangle-v1"}\n~~~';
const sorting = readFileSync("e2e/fixtures/sorting.md", "utf8").replace(/\r\n/g, "\n").trimEnd();
function manifest(markdown: string, chatId?: number): VisualBlock[] {
  // These teaching fixtures use top-level fences. Production positions come from the API.
  const blocks: VisualBlock[] = [];
  let start = 0;
  const lines = markdown.split("\n");
  lines.forEach((line, i) => {
    if (/^(?:~~~|`{3})interactive/.test(line)) start = i + 1;
    if (!/^(?:~~~|`{3})$/.test(line) || !start) return;
    const block_id = (chatId ? "reply" : "lecture") + "-" + start;
    blocks.push({start_line: start, end_line: i+1, kind: lines[start-1].endsWith("block") ? "block" : "visual",
      section_id: chatId ? 7 : null,
      source: chatId ? {kind: "assistant", chat_id: chatId, block_id} : {kind: "lecture", block_id},
      template: lines[start].includes("ellipse-rectangle-v1") ? "ellipse-rectangle-v1" : null});
    start = 0;
  });
  return blocks;
}

async function course(page: Page, markdown = visual, answer = visual, failFirst = false,
  { lectureBlocks = manifest(markdown), sections = [] }: { lectureBlocks?: VisualBlock[]; sections?: Section[] } = {}) {
  const requests: AskRequest[] = [];
  const chats: (ChatResult & {question: string})[] = [{question: "举例", answer, chat_id: 17,
    visual_blocks: manifest(answer, 17)}];
  await page.addInitScript(() => {
    if (window === window.top) sessionStorage.setItem("professorai-selection",
      JSON.stringify({state: {currentLectureId: 1}, version: 0}));
  });
  await page.route(url => url.origin === "http://classroom.test:4187" && url.pathname.startsWith("/api/"), route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/lecture/1/pdf") return route.fulfill({path: "e2e/fixtures/sorting.pdf", contentType: "application/pdf"});
    if (path === "/api/chat") {
      const req: AskRequest = route.request().postDataJSON();
      requests.push(req);
      if (failFirst && requests.length === 1) return route.fulfill({status: 503, json: {detail: "请重试"}});
      const ctx = req.visual_context;
      const summary = ctx?.kind === "template"
        ? "椭圆内接矩形 · " + (ctx.selection.mode === "maximum" ? "已定位最大值" : "手动半宽 2.830") + " · 面积 16.000"
        : ctx?.state.summary;
      const result = {answer: "继续思考", chat_id: 17+requests.length, visual_blocks: [],
        visual_context: ctx?.kind === "template" ? {...ctx, summary:summary!,
          metrics: ctx.selection.mode === "maximum" ? {x:2*Math.SQRT2,y:Math.SQRT2,area:16}
            : {x:2.83,y:1.4134266871684573,area:15.999990098746938}} : ctx ? {...ctx,summary:summary!} : null};
      chats.push({...result, question: req.question});
      return route.fulfill({json: result});
    }
    const body = path === "/api/lecture/1" ? { id: 1, title: "微课", markdown, sections,
      visual_blocks: lectureBlocks, status: "completed", chats,
      pdf_path: "/api/lecture/1/pdf", pdf_name: "讲义.pdf" }
      : path.includes("pdf") ? [] : {items: [], counts: {active: 1, archived: 0, trash: 0}};
    return route.fulfill({json: body});
  });
  await page.goto("/lecture");
  return requests;
}

const markdownCases: {name:string; markdown:string; lecture_block?: VisualBlock}[] =
  JSON.parse(readFileSync("../tests/fixtures/visual-markdown.json", "utf8"));
for (const {name, markdown, lecture_block} of markdownCases) {
  if (!lecture_block) continue;
  test(`脚注图可从原处引用 · ${name}`, async ({page}) => {
    const requests = await course(page, markdown, "", false, { lectureBlocks: [lecture_block] });
    const card = page.locator(".markdownBody [data-footnotes] .interactiveVisualCard");
    await card.getByRole("button", {name:"解释当前结果"}).click();
    const input = page.getByRole("textbox", {name:"课程问题"});
    await input.fill("读数？");
    await input.press("Enter");
    await expect(page.getByText("继续思考")).toBeVisible();
    expect(requests).toHaveLength(1);
    expect(requests[0]).toMatchObject({section_id:lecture_block.section_id, visual_context:{
      kind:"sandbox_state", source:lecture_block.source, state:{summary:"已就绪", params:{}, metrics:{step:1}},
    }});
  });
}

for (const container of [".markdownBody", ".aiBubble"]) {
  test(`放大往返保留同一个 iframe · ${container}`, async ({ page }) => {
    await course(page);
    const card = page.locator(container).locator(".interactiveVisualCard");
    const slider = card.frameLocator("iframe").getByRole("slider");
    const expand = card.getByRole("button", { name: "放大查看图解" });
    await slider.press("ArrowRight");
    await slider.evaluate(input => input.setAttribute("data-instance-marker", "original-document"));
    await expand.click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.frameLocator("iframe").getByRole("slider")).toHaveValue("36");
    await expect(dialog.frameLocator("iframe").getByRole("slider")).toHaveAttribute("data-instance-marker", "original-document");
    expect((await dialog.boundingBox())!.width).toBeGreaterThan(1100);
    await slider.press("ArrowRight");
    await slider.press("Escape");
    await expect(dialog).toHaveCount(0);
    await expect(expand).toBeFocused();
    await expect(slider).toHaveValue("37");
    await expect(card.frameLocator("iframe").locator("output")).toHaveText("37");
    await expand.click();
    await page.getByRole("button", {name: "关闭放大视图"}).press("Escape");
    await expect(expand).toBeFocused();
  });
}

test("折叠、PDF、主题与追加回复保留各图的操作", async ({page}) => {
  const quiz = '~~~interactive-block\n{"type":"quiz","question":"2+2","options":["3","4"],"answer":1}\n~~~';
  const steps = '~~~interactive-block\n{"type":"stepper","steps":["建立方程","化简"]}\n~~~';
  await course(page, [visual, quiz, steps].join("\n\n"));
  const lecture = page.locator(".markdownBody");
  const slider = lecture.frameLocator("iframe").getByRole("slider");
  const reply = page.locator(".aiBubble").first();
  const old = reply.frameLocator("iframe").getByRole("slider");
  await slider.press("ArrowRight");
  await old.press("End");
  await lecture.getByRole("button", {name: /B.*4/}).click();
  await lecture.getByRole("button", {name: "下一步"}).click();
  await page.getByRole("button", {name: "收起问答"}).click();
  await expect(old).toBeHidden();
  await page.getByRole("button", {name: "展开问答"}).click();
  await page.getByRole("button", {name: "收起教材"}).click();
  await page.getByRole("button", {name: "查看教材"}).click();
  await expect(page.locator(".react-pdf__Page canvas")).toBeVisible();
  await page.getByRole("button", {name: "夜读"}).click();
  const input = page.getByRole("textbox", {name: "课程问题"});
  await input.fill("再讲一步");
  await input.press("Enter");
  await expect(page.getByText("继续思考")).toBeVisible();
  await expect(slider).toHaveValue("36");
  await expect(old).toHaveValue("100");
  await expect(lecture.getByText("回答正确")).toBeVisible();
  await expect(lecture.getByText("步骤 2 / 2")).toBeVisible();
  await reply.getByRole("button", {name: "重置交互状态"}).click();
  await expect(old).toHaveValue("35");
  await expect(slider).toHaveValue("36");
});

test("专注阅读时引用图解会退出专注并聚焦可见的问答框", async ({ page }) => {
  await course(page, sorting);
  await page.getByRole("button", { name: "专注", exact: true }).click();
  await expect(page.getByRole("button", { name: "退出专注" })).toBeVisible();
  await page.locator(".markdownBody").getByRole("button", { name: "解释当前结果" }).click();

  const input = page.getByRole("textbox", { name: "课程问题" });
  await expect(input).toBeInViewport({ ratio: 1 });
  await expect(input).toBeFocused();
  const quote = page.locator(".chatComposer .visualQuote");
  await expect(quote).toBeInViewport();
  await expect(quote).toContainText("交换前");
  await expect(page.getByRole("button", { name: "专注", exact: true })).toHaveAttribute("aria-pressed", "false");
});

test("桌面教材分屏暂时隐藏大纲，收起教材后恢复目录偏好", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await course(page, "## 章节一\n\n讲义正文", "", false, {
    sections: [{ id: 1, title: "章节一", level: 2, order: 1, start_line: 1 }],
  });
  const outline = page.getByRole("navigation", { name: "本课章节目录" });
  const toggle = page.getByRole("button", { name: "目录", exact: true });
  const closePDF = page.getByRole("button", { name: "收起教材" });
  const openPDF = page.getByRole("button", { name: "查看教材" });
  await closePDF.click();
  await expect(outline).toBeVisible();
  await openPDF.click();
  await expect(page.locator(".react-pdf__Page canvas")).toBeVisible();
  await expect(outline).toBeHidden();
  await expect(toggle).toBeHidden();
  await page.setViewportSize({ width: 1100, height: 800 });
  await toggle.click();
  await expect(outline).toBeVisible();
  await toggle.click();
  await page.setViewportSize({ width: 1280, height: 800 });
  await closePDF.click();
  await expect(outline).toBeVisible();

  await toggle.click();
  await expect(outline).toBeHidden();
  await openPDF.click();
  await closePDF.click();
  await expect(outline).toBeHidden();
});

test("窄屏从正文和大图引用，保留草稿并用键盘移除发送", async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  const requests = await course(page, sorting);
  const input = page.getByRole("textbox", {name: "课程问题"});
  const card = page.locator(".markdownBody .interactiveVisualCard");
  await input.fill("为什么");
  for (const enlarged of [false, true]) {
    await page.getByRole("button", {name: "收起问答"}).click();
    if (enlarged) await card.getByRole("button", {name: "放大查看图解"}).click();
    await card.getByRole("button", {name: "解释当前结果"}).click();
    await expect(input).toBeFocused();
    await expect(input).toBeInViewport({ratio: 1});
    await expect(input).toHaveValue("为什么");
    await expect(page.locator(".chatComposer .visualQuote")).toContainText("交换前");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await page.getByRole("button", {name: "移除引用"}).press("Enter");
  }
  await input.press("End");
  await input.pressSequentially("?");
  await input.press("Enter");
  await expect(page.getByText("继续思考")).toBeVisible();
  expect(requests[0]).toEqual({lecture_id: 1, section_id: null, question: "为什么?",request_id:expect.any(String)});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

for (const mode of ["slider", "maximum", "sort"] as const) {
  test(`快照冻结、失败重试与历史回放 · ${mode}`, async ({page}) => {
    const requests = await course(page, ellipse, sorting, true);
    expect(await page.evaluate(() => window.isSecureContext)).toBe(false);
    const card = mode === "sort" ? page.locator(".aiBubble .interactiveVisualCard") : page.locator(".ellipseLab").locator("..");
    if (mode === "slider") {
      const slider = card.getByRole("slider");
      await slider.focus();
      for (let i = 0; i < 67; i++) await slider.press("ArrowLeft");
      await expect(slider).toHaveValue("2.83");
    } else if (mode === "maximum") await card.getByRole("button", {name: "定位最大面积"}).click();
    await card.getByRole("button", {name: "解释当前结果"}).click();
    if (mode === "sort") {
      const frame = card.frameLocator("iframe");
      await frame.getByRole("button", {name: "下一步"}).click();
      await expect(frame.locator("#mArray")).toHaveText("[2, 4, 5]");
      await expect(frame.locator(".bub-cmp + .bub-val")).toHaveText(["2", "4"]);
    } else await card.getByRole("button", {name: "重置", exact: true}).click();
    const input = page.getByRole("textbox", {name: "课程问题"});
    await input.fill("为什么？");
    await input.press("Enter");
    await expect(page.getByRole("alert")).toContainText("问题已保留");
    await input.press("Enter");
    await expect(page.getByText("继续思考")).toBeVisible();
    expect(requests).toHaveLength(2);
    expect(requests[0]).toEqual(requests[1]);
    if (mode === "sort") expect(requests[0]).toMatchObject({section_id: 7, visual_context: {
      source: {kind: "assistant", chat_id: 17, block_id: "reply-3"}, kind: "sandbox_state",
      state: {params: {array:[4,2,5], positions:[1,2]}, metrics: {step:1}}}});
    else expect(requests[0]).toMatchObject({section_id: null, visual_context: {source: {kind: "lecture", block_id: "lecture-1"},
      kind: "template", selection: mode === "slider" ? {mode, x: 2.83} : {mode}}});
    if (mode !== "sort") {
      const quote = page.locator(".userBubble .visualQuote");
      await quote.getByText("查看当时读数").click();
      await expect(quote.getByText(mode === "maximum" ? "定位最大面积" : "手动半宽 2.83",{exact:true})).toBeVisible();
    }
    await page.reload();
    if (mode !== "sort") {
      const quote = page.locator(".userBubble .visualQuote");
      await quote.getByText("查看当时读数").click();
      await expect(quote.getByText("模板已复算")).toBeVisible();
      await expect(quote.getByText(mode === "maximum" ? "16" : "15.999990098746938",{exact:true})).toBeVisible();
    }
    await expect(page.locator(".userBubble .visualQuote")).toContainText(
      mode === "sort" ? "交换前：比较位置 1 和位置 2 的 4 与 2" : mode === "slider" ? "手动半宽 2.830" : "已定位最大值");
  });
}

test("从侧栏切换课程并刷新后，只显示当前课程的终审提示", async ({ page }) => {
  const warning = "讲义已生成，终审未完成";
  const date = "2026-12-02T00:00:00Z";
  const lectures = [
    { id: 1, title: "课程 A", heading: "课程 A 的讲义正文", review_warning: warning },
    { id: 2, title: "课程 B", heading: "课程 B 的讲义正文", review_warning: null },
  ];
  const items = lectures.map(({ id, title }) => ({
    id, title, status: "completed", lifecycle: "active", created_at: date,
    archived_at: null, deleted_at: null, lifecycle_revision: 0,
    allowed_actions: ["archive", "trash"], blocked_reason: null,
  }));
  let releaseCourseB!: () => void;
  const courseBReady = new Promise<void>(resolve => { releaseCourseB = resolve; });

  await page.addInitScript(() => {
    if (sessionStorage.getItem("professorai-tasks")) return;
    sessionStorage.setItem("professorai-tasks", JSON.stringify({ version: 0, state: {
      currentTaskId: "task-a", activeTaskIds: ["task-a"], tasksById: {
        "task-a": { taskId: "task-a", status: "running", lectureId: 1, steps: [], completedCount: 0,
          error: null, connectionState: "connecting" },
      },
    } }));
  });

  await page.route(url => url.pathname.startsWith("/api/"), async route => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path === "/api/lecture/tasks/task-a") {
      return route.fulfill({ json: { task_id: "task-a", lecture_id: 1, status: "completed", error: null, review_warning: warning } });
    }
    const course = lectures.find(({ id }) => path === `/api/lecture/${id}`);
    if (course) {
      if (course.id === 2) await courseBReady;
      return route.fulfill({ json: { id: course.id, title: course.title, markdown: `# ${course.heading}`,
        status: "completed", error: null, review_warning: course.review_warning,
        pdf_path: null, pdf_name: null, created_at: date, sections: [], chats: [], visual_blocks: [] } });
    }
    if (path === "/api/lecture-library") {
      return route.fulfill({ json: { items: url.searchParams.get("view") === "active" ? items : [], next_cursor: null,
        counts: { active: 2, archived: 0, trash: 0 } } });
    }
    if (path === "/api/settings") return route.fulfill({ json: { success: false } });
    if (path === "/api/history/pdfs") return route.fulfill({ json: [] });
    return route.abort();
  });

  const sidebar = page.getByRole("complementary", { name: "课程与教材历史" });
  const courseA = sidebar.getByRole("button", { name: /^课程 A/ });
  const courseB = sidebar.getByRole("button", { name: /^课程 B/ });
  const notice = page.getByText(warning, { exact: true });

  await page.goto("/lecture");
  await expect(page.getByRole("heading", { name: lectures[0].heading })).toBeVisible();
  await expect(notice).toHaveCount(1);

  try {
    await courseB.click();
    await expect(courseB).toHaveAttribute("aria-pressed", "true");
    await expect(notice).toHaveCount(0);
  } finally {
    releaseCourseB();
  }
  await expect(page.getByRole("heading", { name: lectures[1].heading })).toBeVisible();
  await expect(notice).toHaveCount(0);

  await page.reload();
  await expect(courseB).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("heading", { name: lectures[1].heading })).toBeVisible();
  await expect(notice).toHaveCount(0);

  await courseA.click();
  await expect(page.getByRole("heading", { name: lectures[0].heading })).toBeVisible();
  await expect(notice).toHaveCount(1);
});

test("旧讲义按原文选章，脚注断线重试和两帧历史可回放", async ({page}) => {
  // This exact manifest and section list are also checked against GET /lecture in pytest.
  const fixture = JSON.parse(readFileSync("../tests/fixtures/legacy-visual-course.json", "utf8"));
  const saved = new Map<string, ChatResult & {question:string}>();
  const requests: AskRequest[] = [];
  await page.addInitScript(() => {
    if (window === window.top) sessionStorage.setItem("professorai-selection",
      JSON.stringify({state:{currentLectureId:1},version:0}));
  });
  await page.route(url => url.pathname.startsWith("/api/"), route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/chat") {
      const req: AskRequest = route.request().postDataJSON();
      requests.push(req);
      const id = req.request_id!;
      const ctx = req.visual_context;
      const prior = saved.get(id);
      if (prior) {
        if (requests.length === 2) return route.fulfill({status:409,
          json:{detail:{code:"request_processing",message:"原提问正在处理"}}});
        return route.fulfill({json:prior});
      }
      const pair = {question:req.question, answer:"已解释",chat_id:saved.size+1,section_id:req.section_id,
        visual_blocks:[],visual_context:ctx?.kind === "sandbox_state" ? {...ctx,summary:ctx.state.summary} : null};
      saved.set(id,pair);
      // Lose the first response after the answer has been committed.
      return requests.length === 1 ? route.abort() : route.fulfill({json:pair});
    }
    if (path === "/api/lecture/1") return route.fulfill({json:{
      id:1,title:"旧讲义",markdown:fixture.markdown,status:"completed",sections:fixture.api_sections,
      visual_blocks:fixture.visual_blocks,chats:[...saved.values()],pdf_path:null,pdf_name:null,error:null}});
    if (path === "/api/history/pdfs") return route.fulfill({json:[]});
    return route.fulfill({json:{items:[],counts:{active:1,archived:0,trash:0}}});
  });
  await page.goto("/lecture");
  const body = page.locator(".markdownBody");
  await body.getByRole("button",{name:"数值实验",exact:true}).click();
  await expect(page.locator("#section-13 button")).toHaveAttribute("aria-pressed","true");
  const note = body.locator("[data-footnotes] .interactiveVisualCard");
  const input = page.getByRole("textbox",{name:"课程问题"});
  await note.getByRole("button",{name:"解释当前结果"}).click();
  await expect(page.locator(".scopeRow")).toContainText("数值实验");
  await input.fill("为什么？");
  await input.press("Enter");
  await expect(page.getByRole("alert")).toContainText("已保留");
  await input.press("Enter");
  await expect(page.locator(".userBubble")).toHaveCount(1);
  expect(requests).toHaveLength(3);
  expect(requests[0]).toEqual(requests[1]);
  expect(requests[1]).toEqual(requests[2]);
  expect(requests[0]).toMatchObject({request_id:expect.any(String),section_id:13,visual_context:{
    source:fixture.visual_blocks[1].source,state:{params:{pair:[4,2]},metrics:{step:1}}}});
  await note.frameLocator("iframe").getByRole("button",{name:"另一组"}).click();
  await note.getByRole("button",{name:"解释当前结果"}).click();
  await input.fill("为什么？");
  await input.press("Enter");
  await expect(page.locator(".userBubble")).toHaveCount(2);
  expect(requests[3].request_id).not.toBe(requests[0].request_id);
  for (const reload of [false,true]) {
    if (reload) await page.reload();
    const cards = page.locator(".userBubble .visualQuote");
    await expect(cards).toHaveCount(2);
    for (const [index, array] of ["[4, 2, 5]","[9, 3, 7]"].entries()) {
      const card = cards.nth(index);
      await expect(card).toContainText("交换前");
      await card.getByText("查看当时读数").click();
      await expect(card.getByText(array,{exact:true})).toBeVisible();
      await expect(card.getByText("[1, 2]",{exact:true})).toBeVisible();
      await expect(card.getByText(index === 0 ? "[4, 2]" : "[9, 3]",{exact:true})).toBeVisible();
      await expect(card.getByText("1",{exact:true})).toBeVisible();
      await expect(card.getByText("图界面上报")).toBeVisible();
    }
  }
});
