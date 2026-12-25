import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import MarkdownViewer from "../components/markdown/MarkdownViewer";
import ChatBubble from "../components/chat/ChatBubble";
import { parseInteractiveBlock } from "../components/interactive/types";
import {
  buildSandboxDocument,
  parseVisualMetadata,
} from "../components/interactive/sandbox";
import { useLectureStore } from "../store/lectureStore";
import { usePDFStore } from "../store/pdfStore";
import { useAppearanceStore } from "../store/appearanceStore";

beforeEach(() => {
  useLectureStore.getState().clear();
  usePDFStore.getState().setPDF("");
  useAppearanceStore.getState().setTheme("cashmere");
});

describe("parseInteractiveBlock 容错解析", () => {
  it("容忍尾随逗号与未双转义的 LaTeX 反斜杠", () => {
    const raw = `{
      "type": "bars",
      "title": "重点分布",
      "items": [
        {
          "label": "拉格朗日乘数法",
          "level": "核心重点",
          "value": 100,
          "description": "构造 $F=f-\\lambda g$ 与 $\\frac{x^2}{16}$ 和 $\\theta$",
        },
      ],
    }`;
    const parsed = parseInteractiveBlock(raw);
    expect(parsed.ok).toBe(true);
    if (parsed.ok && parsed.data.type === "bars") {
      expect(parsed.data.items[0].description).toContain("\\lambda");
      expect(parsed.data.items[0].description).toContain("\\frac");
      expect(parsed.data.items[0].description).toContain("\\theta");
    }
  });

  it("支持别名与字母答案映射", () => {
    const raw = JSON.stringify({
      type: "checkin",
      question: "1 + 1 = ?",
      options: ["1", "2", "3"],
      answer: "B",
      explanation: "基础加法",
    });
    const parsed = parseInteractiveBlock(raw);
    expect(parsed.ok).toBe(true);
    if (parsed.ok && parsed.data.type === "quiz") {
      expect(parsed.data.answer).toBe(1);
    }
  });

  it("损坏的 JSON 返回明确错误而不是抛异常", () => {
    const parsed = parseInteractiveBlock("{broken json");
    expect(parsed.ok).toBe(false);
  });
});

describe("Track A 原生可互动文本组件", () => {
  it("在 MarkdownViewer 中渲染 flow、bars、compare、stepper、quiz 并保留章节点击", () => {
    const md = [
      "# 网络与优化导论",
      "",
      "```interactive-block",
      JSON.stringify({
        type: "flow",
        title: "访问网页链路",
        steps: [
          { label: "用户输入 URL", detail: "解析协议与主机名" },
          { label: "DNS 解析域名", detail: "查询对应 IP 地址" },
        ],
      }),
      "```",
      "",
      "```interactive-block",
      JSON.stringify({
        type: "bars",
        title: "知识重点",
        items: [
          {
            label: "拉格朗日乘数法",
            level: "核心重点",
            value: 100,
            description: "等式约束极值",
            detail: "梯度共线条件",
          },
        ],
      }),
      "```",
      "",
      "```interactive-block",
      JSON.stringify({
        type: "compare",
        title: "进程与线程结构",
        groups: [
          {
            title: "进程 A",
            items: [{ label: "线程 1", detail: "独立栈空间" }],
            shared: "进程内共享资源",
            sharedDetail: "共享堆与代码段",
          },
        ],
        tabs: [
          { label: "并发", summary: "逻辑同时推进", points: ["单核也可并发"] },
          { label: "并行", summary: "物理同时执行", points: ["需要多核 CPU"] },
        ],
      }),
      "```",
      "",
      "## 第二节 推导与检验",
      "",
      "```interactive-block",
      JSON.stringify({
        type: "stepper",
        title: "两步推导",
        steps: [
          { title: "建目标", highlight: "$f(x,y)=4xy$", content: "右上角坐标为 $(x,y)$" },
          { title: "求极值", content: "得到最大面积 16" },
        ],
      }),
      "```",
      "",
      "```interactive-block",
      JSON.stringify({
        type: "quiz",
        question: "最短距离对应什么位置？",
        options: ["任意点", "垂足"],
        answer: 1,
        explanation: "垂线段最短",
      }),
      "```",
    ].join("\n");

    useLectureStore.getState().setLecture(1, "网络与优化导论", md, [
      { id: 101, title: "网络与优化导论", level: 1, order: 1 },
      { id: 102, title: "第二节 推导与检验", level: 2, order: 2 },
    ]);

    const { container } = render(<MarkdownViewer />);

    // Heading section selection stays intact around interactive blocks
    fireEvent.click(screen.getByRole("button", { name: "第二节 推导与检验" }));
    expect(usePDFStore.getState().selectedSectionId).toBe(102);

    // Flow interaction
    const flowCard = container.querySelector('[data-interactive-type="flow"]') as HTMLElement;
    expect(within(flowCard).getByText("解析协议与主机名")).toBeTruthy();
    fireEvent.click(within(flowCard).getByRole("button", { name: "下一步" }));
    expect(within(flowCard).getByText("查询对应 IP 地址")).toBeTruthy();

    // Bars interaction
    const bar = screen.getByRole("progressbar", { name: "拉格朗日乘数法" });
    expect(bar.getAttribute("aria-valuenow")).toBe("100");
    fireEvent.click(screen.getByText("拉格朗日乘数法"));
    expect(screen.getByText("梯度共线条件")).toBeTruthy();

    // Compare architecture + tabs interaction
    fireEvent.click(screen.getByRole("button", { name: "线程 1" }));
    expect(screen.getByText("独立栈空间")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "进程内共享资源" }));
    expect(screen.getByText("共享堆与代码段")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "并行" }));
    expect(screen.getByText("物理同时执行")).toBeTruthy();

    // Stepper interaction
    const stepperCard = container.querySelector('[data-interactive-type="stepper"]') as HTMLElement;
    expect(within(stepperCard).getByText("步骤 1 / 2")).toBeTruthy();
    fireEvent.click(within(stepperCard).getByRole("button", { name: "下一步" }));
    expect(within(stepperCard).getByText("得到最大面积 16")).toBeTruthy();
    fireEvent.click(within(stepperCard).getByRole("button", { name: "展开全部" }));
    expect(within(stepperCard).getByText("步骤 1")).toBeTruthy();
    expect(within(stepperCard).getByText("步骤 2")).toBeTruthy();

    // Quiz interaction
    fireEvent.click(screen.getByRole("button", { name: /任意点/ }));
    expect(screen.getByText("正确答案是 B")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "重新作答" }));
    fireEvent.click(screen.getByRole("button", { name: /垂足/ }));
    expect(screen.getByText("回答正确")).toBeTruthy();
    expect(screen.getByText("垂线段最短")).toBeTruthy();
  });

  it("损坏的 interactive-block 优雅降级并允许查看源码", () => {
    const md = "```interactive-block\n{bad json\n```";
    useLectureStore.getState().setLecture(1, "容错测试", md, []);
    render(<MarkdownViewer />);

    expect(screen.getByText(/内容格式有轻微偏差/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "查看原始内容" }));
    expect(screen.getByText("{bad json")).toBeTruthy();
  });
});

describe("Track B 沙箱交互式可视化实验台", () => {
  it("构建严格隔离沙箱文档（CSP 无外部网络、无 allow-same-origin）", () => {
    const code = [
      "<!-- title: 椭圆内接矩形面积演示 | canvas: dark | height: 360 -->",
      '<div class="viz-root"><svg viewBox="0 0 400 200"></svg></div>',
    ].join("\n");
    const meta = parseVisualMetadata(code);
    expect(meta.title).toBe("椭圆内接矩形面积演示");
    expect(meta.canvas).toBe("dark");
    expect(meta.initialHeight).toBe(360);

    const doc = buildSandboxDocument(meta, {
      theme: "scholar",
      canvasMode: "dark",
      instanceId: "test-1",
    });
    expect(doc).toContain("default-src 'none'");
    expect(doc).toContain('data-mode="dark"');
    expect(doc).toContain("professor-viz-resize");
  });

  it("支持深浅画布切换、放大弹窗、查看源码、安全高度同步与异常提示", () => {
    const visualCode = [
      "<!-- title: 点到直线最短距离 | canvas: dark -->",
      '<div class="viz-root"><svg viewBox="0 0 320 180"></svg></div>',
    ].join("\n");
    const md = `\`\`\`interactive-visual\n${visualCode}\n\`\`\``;
    useLectureStore.getState().setLecture(2, "几何直观", md, []);

    render(<MarkdownViewer />);

    const iframe = screen.getByTitle("点到直线最短距离") as HTMLIFrameElement;
    expect(iframe.getAttribute("sandbox")).toBe("allow-scripts");
    expect(iframe.getAttribute("sandbox")).not.toContain("allow-same-origin");
    expect(iframe.getAttribute("srcdoc")).toContain("default-src 'none'");

    // Toggle dark/light stage
    fireEvent.click(screen.getByRole("button", { name: "切换浅色画布" }));
    expect(screen.getByRole("button", { name: "切换深色画布" })).toBeTruthy();

    // Open & close expanded modal
    fireEvent.click(screen.getByRole("button", { name: "放大查看图解" }));
    expect(screen.getByRole("dialog", { name: "点到直线最短距离" })).toBeTruthy();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBe(null);

    // Toggle source code
    fireEvent.click(screen.getByRole("button", { name: "查看图解源码" }));
    expect(screen.getByText(/viewBox="0 0 320 180"/)).toBeTruthy();

    // Verify postMessage source validation + resize clamping + runtime error alert
    const fakeWindow = { postMessage: vi.fn() } as unknown as Window;
    Object.defineProperty(iframe, "contentWindow", {
      value: fakeWindow,
      configurable: true,
    });
    const srcDoc = iframe.getAttribute("srcdoc") || "";
    const idMatch = srcDoc.match(/var ID = ("[^"]+");/);
    expect(idMatch).toBeTruthy();
    const instanceId = JSON.parse(idMatch![1]);

    // Untrusted source must be ignored
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "professor-viz-resize", id: instanceId, height: 500 },
          source: window,
        }),
      );
    });
    expect(iframe.style.height).toBe("320px");

    // Matching source updates height safely
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { type: "professor-viz-resize", id: instanceId, height: 480 },
          source: fakeWindow,
        }),
      );
    });
    expect(iframe.style.height).toBe("480px");

    // Runtime error from sandbox surfaces clean alert
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            type: "professor-viz-error",
            id: instanceId,
            message: "ReferenceError: x is not defined",
          },
          source: fakeWindow,
        }),
      );
    });
    expect(screen.getByRole("alert").textContent).toContain("x is not defined");
  });
});

describe("助教问答（ChatBubble）与别名自动识别", () => {
  it("助手回复渲染交互卡片与沙箱，用户消息保持普通代码不执行", () => {
    const assistantMd = [
      "这里用图解说明：",
      "```interactive",
      JSON.stringify({
        type: "flow",
        title: "请求链路",
        steps: ["发起请求", "返回响应"],
      }),
      "```",
      "```interactive",
      '<!-- title: 迷你曲线 --><svg viewBox="0 0 200 100"></svg>',
      "```",
    ].join("\n");

    const { rerender } = render(
      <ChatBubble role="assistant" content={assistantMd} />,
    );
    expect(screen.getByText("请求链路")).toBeTruthy();
    expect(screen.getByTitle("迷你曲线")).toBeTruthy();

    rerender(<ChatBubble role="user" content={assistantMd} />);
    expect(screen.queryByTitle("迷你曲线")).toBe(null);
  });
});

describe("缺少数值或答案时保留教学内容", () => {
  it.each([[0,0], ["B",1], [undefined,null], [99,null], [0.5,null], [-1,null]])(
    "原始答案 %s 映射到 %s", (raw, expected) => {
      const result = parseInteractiveBlock(JSON.stringify({type:"quiz", question:"2+2", options:["3","4"], answer:raw}));
      expect(result).toMatchObject({ok:true, data:{answer:expected}});
    });
  it("清洗选项时按原序号映射，失效答案不判分", () => {
    const source = {type:"quiz", question:"2+2", options:["3"," ","4"]};
    expect(parseInteractiveBlock(JSON.stringify({...source, answer:"C"}))).toMatchObject({data:{answer:1}});
    render(<ChatBubble role="assistant" content={'~~~interactive-block\n'+JSON.stringify({...source,answer:"B"})+'\n~~~'}/>);
    fireEvent.click(screen.getByRole("button",{name:/3/}));
    expect(screen.getByText("这道题缺少可核对的答案")).toBeTruthy();
    expect(screen.queryByRole("status")).toBe(null);
  });
  it.each([false,true])("只有数值有效的条目会绘制进度条，逆序 %s", reverse => {
    const items = [{label:"零",value:0},{label:"满",value:"100"},{label:"核心",level:"重要"},
      {label:"无值"},{label:"越界",value:101},{label:"无效",value:"缺考"}];
    render(<ChatBubble role="assistant" content={'~~~interactive-block\n'+JSON.stringify({
      type:"bars",items:reverse ? items.reverse() : items})+'\n~~~'}/>);
    expect(screen.getAllByRole("progressbar")).toHaveLength(2);
    expect(screen.getByRole("progressbar",{name:"零"}).getAttribute("aria-valuenow")).toBe("0");
    expect(screen.getByRole("progressbar",{name:"满"}).getAttribute("aria-valuenow")).toBe("100");
    expect(screen.getByText("重要")).toBeTruthy();
  });
});
