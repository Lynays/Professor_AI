import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import api from "../api/axios";
import { fetchLectureDetail } from "../api/lecture";
import { fetchLectureLibrary } from "../api/lectureLibrary";
import LectureItem from "../components/sidebar/LectureItem";
import LectureProgress from "../components/lecture/LectureProgress";
import MarkdownViewer from "../components/markdown/MarkdownViewer";
import LecturePage from "../pages/LecturePage";
import LectureService from "../services/lectureService";
import WorkspaceClient from "../services/workspaceClient";
import { useChatStore } from "../store/chatStore";
import { useHistoryStore } from "../store/historyStore";
import { useLectureStore } from "../store/lectureStore";
import { usePDFStore } from "../store/pdfStore";
import { useTaskStore } from "../store/taskStore";
import {
  WORKSPACE_TAB_ID_KEY,
  resolveTabClientId,
  useWorkspaceStore,
} from "../store/workspaceStore";

vi.mock("../api/lecture", () => ({
  fetchLectureDetail: vi.fn(),
  startLecture: vi.fn(),
}));
vi.mock("../api/lectureLibrary", () => ({
  fetchLectureLibrary: vi.fn(),
}));
vi.mock("../api/history", () => ({
  fetchPDFHistory: vi.fn(async () => []),
}));
vi.mock("../services/settingsService", () => ({
  default: { load: vi.fn(async () => null), save: vi.fn() },
}));

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  url: string;
  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;

  constructor(url: string) {
    this.url = url;
    FakeEventSource.instances.push(this);
  }

  emitOpen() {
    this.onopen?.();
  }

  emitData(payload: unknown) {
    this.onmessage?.(new MessageEvent("message", { data: JSON.stringify(payload) }));
  }

  close() {
    this.closed = true;
  }
}

const originalEventSource = globalThis.EventSource;

beforeEach(() => {
  vi.clearAllMocks();
  FakeEventSource.instances = [];
  vi.stubGlobal("EventSource", FakeEventSource);
  vi.spyOn(api, "post").mockResolvedValue({ data: { ok: true } });
  vi.mocked(fetchLectureLibrary).mockResolvedValue({
    items: [],
    next_cursor: null,
    counts: { active: 0, archived: 0, trash: 0 },
  });
  useLectureStore.getState().clear();
  useHistoryStore.getState().clear();
  usePDFStore.getState().setPDF("", "");
  useChatStore.getState().clear();
  useTaskStore.setState({
    tasksById: {},
    activeTaskIds: [],
    currentTaskId: null,
    submitting: false,
    submissionError: null,
  });
  useWorkspaceStore.getState().reset();
});

afterEach(() => {
  if (originalEventSource) {
    vi.stubGlobal("EventSource", originalEventSource);
  } else {
    vi.unstubAllGlobals();
  }
});

describe("MCP 工作区在线协同与深链路由", () => {
  it("访问 /lecture/:lectureId 自动选中并加载指定课程", async () => {
    vi.mocked(fetchLectureDetail).mockResolvedValueOnce({
      id: 42,
      title: "深链测试课",
      markdown: "# 深链测试课\n\n正文内容",
      pdf_path: null,
      pdf_name: null,
      created_at: "2026-12-05T06:00:00Z",
      status: "completed",
      error: null,
      sections: [],
      visual_blocks: [],
      chats: [],
    });

    render(
      <MemoryRouter initialEntries={["/lecture/42"]}>
        <Routes>
          <Route path="/lecture/:lectureId" element={<LecturePage />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(useHistoryStore.getState().currentLectureId).toBe(42);
      expect(useLectureStore.getState().id).toBe(42);
    });
    expect(screen.getByText("正文内容")).toBeTruthy();
  });

  it("收到 open_lecture / lecture_updated / lecture_completed 无闪烁同步并释放窗口", async () => {
    const navigated: string[] = [];
    vi.mocked(fetchLectureDetail)
      .mockResolvedValueOnce({
        id: 77,
        title: "图论精讲",
        markdown: "# 图论精讲\n\n## 第一单元\n\n第一单元正文",
        pdf_path: null,
        pdf_name: null,
        created_at: "2026-12-05T06:00:00Z",
        status: "draft",
        error: null,
        sections: [{ id: 1, title: "第一单元", level: 2, order: 1 }],
        visual_blocks: [],
        chats: [],
      })
      .mockResolvedValueOnce({
        id: 77,
        title: "图论精讲",
        markdown: "# 图论精讲\n\n## 第一单元\n\n第一单元正文\n\n## 第二单元\n\n定稿正文",
        pdf_path: null,
        pdf_name: null,
        created_at: "2026-12-05T06:00:00Z",
        status: "completed",
        error: null,
        sections: [
          { id: 1, title: "第一单元", level: 2, order: 1 },
          { id: 2, title: "第二单元", level: 2, order: 2 },
        ],
        visual_blocks: [],
        chats: [],
      });

    const stop = WorkspaceClient.start((to) => navigated.push(to));
    const sse = FakeEventSource.instances[0];
    expect(sse.url).toContain("/workspace/events?client_id=");

    render(
      <>
        <LectureProgress />
        <MarkdownViewer />
      </>,
    );

    act(() => {
      sse.emitOpen();
      sse.emitData({
        type: "open_lecture",
        lecture_id: 77,
        title: "图论精讲",
        status: "draft",
        completed_units: 0,
        total_units: 2,
        label: "正在规划课程",
        source_agent: "Codex",
      });
    });

    expect(navigated).toEqual(["/lecture/77"]);
    expect(useWorkspaceStore.getState().activeDraft?.lectureId).toBe(77);
    expect(screen.getByText(/Codex 正在编写课程 · 第 0 \/ 2 单元/)).toBeTruthy();

    // While markdown is still empty and status === draft, show clear draft empty state
    act(() => {
      useLectureStore.getState().setLecture(77, "图论精讲", "", [], "draft");
    });
    expect(screen.getByText("外部大脑正在编写课程，首个单元完成后将自动显示")).toBeTruthy();

    // Unit 1 arrives -> refreshQuiet updates markdown in-place without flashing detailLoading
    act(() => {
      sse.emitData({
        type: "lecture_updated",
        lecture_id: 77,
        completed_units: 1,
        total_units: 2,
        label: "第一单元已写入",
      });
    });

    await waitFor(() => {
      expect(useLectureStore.getState().markdown).toContain("第一单元正文");
    });
    expect(useLectureStore.getState().detailLoading).toBe(false);
    expect(screen.getByText(/第 1 \/ 2 单元（第一单元已写入）/)).toBeTruthy();

    // Case B library_updated must NOT navigate away or disturb current lecture
    act(() => {
      sse.emitData({ type: "library_updated", lecture_id: 88 });
    });
    expect(navigated).toEqual(["/lecture/77"]);

    // Finalize clears activeDraft and updates status to completed
    act(() => {
      sse.emitData({ type: "lecture_completed", lecture_id: 77, title: "图论精讲" });
    });
    await waitFor(() => {
      expect(useWorkspaceStore.getState().activeDraft).toBeNull();
      expect(useLectureStore.getState().status).toBe("completed");
    });

    stop();
  });

  it("点击释放此窗口按钮主动向后端发送 release_draft 并清除草稿占用", () => {
    useWorkspaceStore.getState().setActiveDraft({
      lectureId: 91,
      title: "操作系统",
      completedUnits: 2,
      totalUnits: 6,
      label: "第二单元",
      sourceAgent: "AGY",
    });
    useHistoryStore.getState().selectLecture(91);

    render(<LectureProgress />);
    fireEvent.click(screen.getByRole("button", { name: "释放此窗口（转后台继续）" }));

    expect(useWorkspaceStore.getState().activeDraft).toBeNull();
    expect(api.post).toHaveBeenCalledWith(
      expect.stringContaining("/workspace/clients/"),
      expect.objectContaining({ release_draft: true }),
    );
  });

  it("侧边栏仅对 MCP / 草稿课程显示克制徽标，老课程保持简洁", () => {
    const baseItem = {
      lifecycle: "active" as const,
      created_at: "2026-12-05T06:00:00Z",
      archived_at: null,
      deleted_at: null,
      lifecycle_revision: 0,
      allowed_actions: ["archive" as const, "trash" as const],
      blocked_reason: null,
    };

    render(
      <>
        <LectureItem
          lecture={{ ...baseItem, id: 1, title: "传统课", status: "completed", source_type: "web", source_agent: null }}
          collapsed={false}
        />
        <LectureItem
          lecture={{ ...baseItem, id: 2, title: "Codex课", status: "completed", source_type: "mcp", source_agent: "codex-cli" }}
          collapsed={false}
        />
        <LectureItem
          lecture={{ ...baseItem, id: 3, title: "草稿课", status: "draft", source_type: "mcp", source_agent: "agy" }}
          collapsed={false}
        />
      </>,
    );

    expect(screen.getByText("Codex")).toBeTruthy();
    expect(screen.getByText("草稿")).toBeTruthy();
    expect(screen.queryByText("web")).toBeNull();
  });

  it("同标签页 F5 刷新保留 sessionStorage clientId 并通过 draft_attached 恢复进度条", () => {
    sessionStorage.clear();
    const firstId = resolveTabClientId();
    const afterRefreshId = resolveTabClientId();
    expect(afterRefreshId).toBe(firstId);
    expect(sessionStorage.getItem(WORKSPACE_TAB_ID_KEY)).toBe(firstId);

    // Simulating a brand-new sibling tab (fresh sessionStorage) yields a distinct clientId
    sessionStorage.clear();
    const siblingTabId = resolveTabClientId();
    expect(siblingTabId).not.toBe(firstId);

    const stop = WorkspaceClient.start(() => {});
    const sse = FakeEventSource.instances[0];
    render(<LectureProgress />);

    act(() => {
      sse.emitOpen();
      sse.emitData({
        type: "draft_attached",
        lecture_id: 77,
        title: "刷新恢复课",
        status: "draft",
        completed_units: 2,
        total_units: 6,
        label: "第二单元已写入",
        source_agent: "Codex",
      });
    });

    expect(useWorkspaceStore.getState().activeDraft?.completedUnits).toBe(2);
    expect(screen.getByText(/Codex 正在编写课程 · 第 2 \/ 6 单元（第二单元已写入）/)).toBeTruthy();
    stop();
  });

  it("SSE 断线期间草稿定稿，重连先对账课程状态再上报空闲并解锁问答", async () => {
    let resolveDetail!: (value: Awaited<ReturnType<typeof fetchLectureDetail>>) => void;
    const pendingDetail = new Promise<Awaited<ReturnType<typeof fetchLectureDetail>>>((resolve) => {
      resolveDetail = resolve;
    });

    const stop = WorkspaceClient.start(() => {});
    const sse1 = FakeEventSource.instances[0];

    act(() => {
      sse1.emitOpen();
      sse1.emitData({
        type: "open_lecture",
        lecture_id: 77,
        title: "断线恢复课",
        status: "draft",
        completed_units: 1,
        total_units: 2,
        label: "第一单元已写入",
        source_agent: "Codex",
      });
      useLectureStore.getState().setLecture(
        77,
        "断线恢复课",
        "# 断线恢复课\n\n## 第一单元\n\n草稿内容",
        [{ id: 1, title: "第一单元", level: 2, order: 1 }],
        "draft",
      );
    });

    vi.mocked(api.post).mockClear();
    vi.mocked(fetchLectureDetail).mockReturnValueOnce(pendingDetail);

    // Simulate SSE disconnect and scheduled reconnect
    vi.useFakeTimers();
    try {
      act(() => {
        sse1.onerror?.();
      });
      expect(useWorkspaceStore.getState().connected).toBe(false);

      act(() => {
        vi.advanceTimersByTime(1100);
      });
    } finally {
      vi.useRealTimers();
    }

    expect(FakeEventSource.instances).toHaveLength(2);
    const sse2 = FakeEventSource.instances[1];

    act(() => {
      sse2.emitOpen();
    });

    // While status reconciliation is in flight, client must NOT report stale mcp_draft busy state
    expect(fetchLectureDetail).toHaveBeenCalledWith(77);
    expect(api.post).not.toHaveBeenCalled();

    // Backend completed the draft while SSE was down
    await act(async () => {
      resolveDetail({
        id: 77,
        title: "断线恢复课",
        markdown: "# 断线恢复课\n\n## 第一单元\n\n草稿内容\n\n## 第二单元\n\n最终定稿",
        pdf_path: null,
        pdf_name: null,
        created_at: "2026-12-06T06:00:00Z",
        status: "completed",
        error: null,
        sections: [
          { id: 10, title: "第一单元", level: 2, order: 1 },
          { id: 11, title: "第二单元", level: 2, order: 2 },
        ],
        visual_blocks: [],
        chats: [],
      });
      await pendingDetail;
    });

    await waitFor(() => {
      expect(useWorkspaceStore.getState().activeDraft).toBeNull();
      expect(useLectureStore.getState().status).toBe("completed");
      expect(useLectureStore.getState().markdown).toContain("最终定稿");
      expect(api.post).toHaveBeenCalledWith(
        expect.stringContaining("/workspace/clients/"),
        expect.objectContaining({
          busy: false,
          busy_reason: "none",
          lecture_id: 77,
          release_draft: false,
        }),
      );
    });

    stop();
  });

  it("静默刷新课程（PDF 未变）时准确对账重建后的章节 ID、避免 ID 复用串章并清理过期引用与重试请求", async () => {
    const initialSections = [
      { id: 1, title: "线性代数", level: 1, order: 1 },
      { id: 2, title: "向量空间", level: 2, order: 2 },
      { id: 3, title: "特征值", level: 2, order: 3 },
    ];
    useHistoryStore.getState().selectLecture(55);
    useLectureStore.getState().setLecture(
      55,
      "线性代数",
      "# 线性代数\n\n## 向量空间\n\n旧正文\n\n## 特征值\n\n旧特征值",
      initialSections,
      "completed",
      [
        {
          source: { kind: "lecture", block_id: "blk-vec" },
          section_id: 2,
          start_line: 5,
          end_line: 8,
          kind: "visual",
          template: null,
        },
      ],
    );
    usePDFStore.getState().setSection(2, "向量空间");
    useChatStore.getState().setPending({
      context: {
        version: 1,
        source: { kind: "lecture", block_id: "blk-vec" },
        kind: "sandbox_state",
        state: { summary: "向量图解", params: {}, metrics: {} },
      },
      sectionId: 2,
      summary: "向量图解",
    });
    useChatStore.getState().setRetry({
      lecture_id: 55,
      section_id: 2,
      question: "为什么基的个数唯一？",
      request_id: "req-stale-1",
    });

    // Subcase A: MCP revision inserts a heading before "向量空间", SQLite reuses id=2 for "前置知识",
    // while "向量空间" moves to id=3 (PDF unchanged!).
    vi.mocked(fetchLectureDetail).mockResolvedValueOnce({
      id: 55,
      title: "线性代数",
      markdown: "# 线性代数\n\n## 前置知识\n\n新增\n\n## 向量空间\n\n新正文\n\n## 特征值\n\n旧特征值",
      pdf_path: null,
      pdf_name: null,
      created_at: "2026-12-06T06:00:00Z",
      status: "completed",
      error: null,
      sections: [
        { id: 1, title: "线性代数", level: 1, order: 1 },
        { id: 2, title: "前置知识", level: 2, order: 2 },
        { id: 3, title: "向量空间", level: 2, order: 3 },
        { id: 4, title: "特征值", level: 2, order: 4 },
      ],
      visual_blocks: [
        {
          source: { kind: "lecture", block_id: "blk-vec" },
          section_id: 3,
          start_line: 9,
          end_line: 12,
          kind: "visual",
          template: null,
        },
      ],
      chats: [],
    });

    await LectureService.refreshQuiet(55);

    expect(usePDFStore.getState().selectedSectionId).toBe(3);
    expect(usePDFStore.getState().selectedSection).toBe("向量空间");
    expect(useChatStore.getState().pending?.sectionId).toBe(3);
    expect(useChatStore.getState().retry).toBeNull();

    // Subcase B: Revision removes/renames "向量空间" and removes the diagram block.
    useChatStore.getState().setRetry({
      lecture_id: 55,
      section_id: 3,
      question: "旧追问",
      request_id: "req-stale-2",
    });
    vi.mocked(fetchLectureDetail).mockResolvedValueOnce({
      id: 55,
      title: "线性代数",
      markdown: "# 线性代数\n\n## 前置知识\n\n新增\n\n## 特征值\n\n新特征值",
      pdf_path: null,
      pdf_name: null,
      created_at: "2026-12-06T06:00:00Z",
      status: "completed",
      error: null,
      sections: [
        { id: 10, title: "线性代数", level: 1, order: 1 },
        { id: 11, title: "前置知识", level: 2, order: 2 },
        { id: 12, title: "特征值", level: 2, order: 3 },
      ],
      visual_blocks: [],
      chats: [],
    });

    await LectureService.refreshQuiet(55);

    expect(usePDFStore.getState().selectedSectionId).toBeNull();
    expect(usePDFStore.getState().selectedSection).toBe("");
    expect(useChatStore.getState().pending).toBeNull();
    expect(useChatStore.getState().retry).toBeNull();
  });
});
