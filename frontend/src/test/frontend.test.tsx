import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import Home from "../pages/Home";
import LecturePage from "../pages/LecturePage";
import api from "../api/axios";
import { loadSettings } from "../api/settings";
import LectureService from "../services/lectureService";
import { fetchLectureLibrary } from "../api/lectureLibrary";
import { fetchLectureDetail } from "../api/lecture";
import { fetchLectureTask, subscribeLectureProgress } from "../services/lectureTaskClient";
import type { LectureDetail } from "../api/lecture";
import ProfilePage from "../pages/ProfilePage";
import ChatInput from "../components/chat/ChatInput";
import LectureInput from "../components/lecture/lectureInput";
import LectureProgress from "../components/lecture/LectureProgress";
import MarkdownViewer from "../components/markdown/MarkdownViewer";
import ChatService from "../services/chatService";
import SettingsService from "../services/settingsService";
import { messagesFor, useChatStore } from "../store/chatStore";
import { useLectureStore } from "../store/lectureStore";
import { useTaskStore } from "../store/taskStore";
import { useComposerStore } from "../store/composerStore";
import { useSettingsStore } from "../store/settingsStore";
import { usePracticeStore } from "../store/practiceStore";
import { useProfileStore } from "../store/profileStore";
import { useHistoryStore } from "../store/historyStore";
import { askQuestion } from "../api/chat";
import { generatePractice, submitPractice } from "../api/practice";
import { getProfile, getLearningProfile } from "../api/profile";
vi.mock("../api/lecture", () => ({
  fetchLectureDetail: vi.fn(),
  startLecture: vi.fn(),
}));
vi.mock("../services/lectureTaskClient", () => ({
  fetchLectureTask: vi.fn(),
  subscribeLectureProgress: vi.fn(),
}));
vi.mock("../api/lectureLibrary", () => ({ fetchLectureLibrary: vi.fn() }));
vi.mock("../api/history", () => ({ fetchPDFHistory: vi.fn(async () => []) }));
vi.mock("../api/chat", () => ({ askQuestion: vi.fn() }));
vi.mock("../api/practice", () => ({
  generatePractice: vi.fn(),
  submitPractice: vi.fn(),
}));
vi.mock("../api/profile", () => ({
  getProfile: vi.fn(),
  getLearningProfile: vi.fn(),
  updateProfile: vi.fn(),
}));
vi.mock("../services/settingsService", () => ({
  default: { load: vi.fn(), save: vi.fn() },
}));
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
}
const practice = {
  practice_id: 11,
  questions: [
    { id: 1, question: "问题", difficulty: "easy", knowledge_point: "概率" },
  ],
};
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(fetchLectureLibrary).mockResolvedValue({ items: [], next_cursor: null, counts: { active: 0, archived: 0, trash: 0 } });
  useLectureStore.getState().clear();
  useTaskStore.setState({ tasksById: {}, activeTaskIds: [], currentTaskId: null, submitting: false, submissionError: null });
  useComposerStore.setState({ mode: "template", templateId: "universal-teaching", topic: "", customPrompt: "", draftRevision: 0 });
  useLectureStore.getState().setLecture(1, "课程 A", "正文");
  useChatStore.getState().clear();
  usePracticeStore.setState({ sessions: {} });
  useHistoryStore.getState().clear();
  useSettingsStore.getState().update({ provider: "openrouter", model: "", hasApiKey: false });
  useProfileStore.getState().clear();
});
describe("问答请求", () => {
  it("编号冲突保留引用并提示重新发送，下一次发送使用新编号", async () => {
    const api = vi.mocked(askQuestion);
    api.mockRejectedValueOnce({response:{status:409,data:{detail:{
      code:"request_id_conflict",message:"发送编号已用于另一条问题，请重新发送",
    }}}}).mockResolvedValueOnce({answer:"已解答",chat_id:7});
    useChatStore.getState().setPending({summary:"交换前",sectionId:null,context:{
      version:1,kind:"sandbox_state",source:{kind:"lecture",block_id:"graph"},
      state:{summary:"交换前",params:{},metrics:{step:1}},
    }});
    render(<ChatInput/>);
    fireEvent.change(screen.getByLabelText("课程问题"),{target:{value:"为什么？"}});
    fireEvent.click(screen.getByRole("button",{name:"发送问题"}));
    expect((await screen.findByRole("alert")).textContent).toContain("请重新发送");
    expect(screen.queryByText("刷新课程图解")).toBeNull();
    fireEvent.click(screen.getByRole("button",{name:"发送问题"}));
    await waitFor(() => expect(useChatStore.getState().messages).toHaveLength(2));
    const [first, second] = api.mock.calls.map(([request]) => request);
    expect(first.request_id).not.toBe(second.request_id);
    expect(first.visual_context).toEqual(second.visual_context);
  });
  it("历史已载入同一回答时按 chat_id 合并", async () => {
    const pair = {question:"为什么？",answer:"已解答",chat_id:14};
    useChatStore.setState({messages:messagesFor(pair)});
    vi.mocked(askQuestion).mockResolvedValueOnce(pair);
    await ChatService.ask(pair.question);
    expect(useChatStore.getState().messages).toEqual(messagesFor(pair));
  });
  it("失败保留问题且不把网络错误保存为 AI 回答", async () => {
    vi.mocked(askQuestion).mockRejectedValue(new Error("连接失败"));
    render(<ChatInput />);
    fireEvent.change(screen.getByLabelText("课程问题"), {
      target: { value: "如何理解先验？" },
    });
    fireEvent.click(screen.getByRole("button", { name: "发送问题" }));
    await screen.findByRole("alert");
    expect(
      (screen.getByLabelText("课程问题") as HTMLTextAreaElement).value,
    ).toBe("如何理解先验？");
    expect(useChatStore.getState().messages).toEqual([]);
  });
  it("离开再回到同一课程不接收旧会话回复", async () => {
    const pending = deferred<{ answer: string }>();
    vi.mocked(askQuestion).mockReturnValue(pending.promise);
    const request = ChatService.ask("旧问题");
    useChatStore.getState().clear();
    useLectureStore.getState().setLecture(2, "B", "B");
    useLectureStore.getState().setLecture(1, "A", "A");
    pending.resolve({ answer: "旧回答" });
    await request;
    expect(useChatStore.getState().messages).toEqual([]);
  });
  it("未完成课程不能发起问答", async () => {
    useLectureStore.getState().setLecture(1, "失败", "", [], "failed");
    await expect(ChatService.ask("问题")).rejects.toThrow("已完成");
    expect(askQuestion).not.toHaveBeenCalled();
  });
});
describe("练习会话", () => {
  it("答案按课程保留，生成中的响应不覆盖另一课程", async () => {
    vi.mocked(generatePractice).mockResolvedValueOnce(practice);
    await usePracticeStore.getState().generate(1);
    usePracticeStore.getState().answer(1, 1, "A 的答案");
    const pending = deferred<typeof practice>();
    vi.mocked(generatePractice).mockReturnValueOnce(pending.promise);
    const request = usePracticeStore.getState().generate(2);
    expect(usePracticeStore.getState().sessions[1].answers[1]).toBe("A 的答案");
    pending.resolve({ ...practice, practice_id: 22 });
    await request;
    expect(usePracticeStore.getState().sessions[1].practice?.practice_id).toBe(
      11,
    );
    expect(usePracticeStore.getState().sessions[2].practice?.practice_id).toBe(
      22,
    );
  });
  it("连续提交只批改一次，失败保留答案可重试", async () => {
    vi.mocked(generatePractice).mockResolvedValue(practice);
    await usePracticeStore.getState().generate(1);
    usePracticeStore.getState().answer(1, 1, "答案");
    const pending = deferred<never>();
    vi.mocked(submitPractice).mockReturnValue(pending.promise);
    const request = usePracticeStore.getState().submit(1);
    await usePracticeStore.getState().submit(1);
    expect(submitPractice).toHaveBeenCalledTimes(1);
    pending.reject(new Error("网络异常"));
    await request;
    expect(usePracticeStore.getState().sessions[1].answers[1]).toBe("答案");
    expect(usePracticeStore.getState().sessions[1].busy).toBe(null);
  });
});
describe("设置", () => {
  it.each([true, false])("模型名为空时显示部署的 Gemini 配置和密钥状态（%s）", async (hasApiKey) => {
    const get = vi.spyOn(api, "get").mockResolvedValueOnce({
      data: { success: true, provider: "gemini", model_name: "", has_api_key: hasApiKey, use_local_model: false },
    });
    vi.mocked(SettingsService.load).mockImplementation(loadSettings);
    vi.mocked(SettingsService.save).mockResolvedValue({ success: true });
    try {
      render(<MemoryRouter><Home /></MemoryRouter>);
      const key = await screen.findByLabelText<HTMLInputElement>("Gemini API Key");
      expect(screen.getByRole("button", { name: "Google AI Studio" }).getAttribute("aria-pressed")).toBe("true");
      expect(get).toHaveBeenCalledWith("/settings");
      expect(key.value).toBe("");
      expect(key.placeholder).toBe(hasApiKey ? "已配置，留空继续使用" : "输入你的 API Key");
      const model = screen.getByLabelText<HTMLInputElement>("Gemini 模型名称");
      expect(model.value).toBe("");
      const save = screen.getByRole<HTMLButtonElement>("button", { name: "保存并进入课堂" });
      expect(save.disabled).toBe(true);
      fireEvent.change(model, { target: { value: "gemini-test" } });
      await waitFor(() => expect(save.disabled).toBe(false));
      fireEvent.click(save);
      if (hasApiKey) {
        await waitFor(() => expect(SettingsService.save).toHaveBeenCalledWith({ provider: "gemini", model: "gemini-test", apiKey: "" }));
      } else {
        expect(screen.getByRole("alert").textContent).toContain("请输入 Gemini API Key");
        expect(SettingsService.save).not.toHaveBeenCalled();
      }
    } finally {
      get.mockRestore();
    }
  });
  it("晚到的设置不覆盖用户输入", async () => {
    const pending = deferred<{
      provider: "openrouter";
      model: string;
      hasApiKey: boolean;
    }>();
    vi.mocked(SettingsService.load).mockReturnValue(pending.promise);
    render(
      <MemoryRouter>
        <Home />
      </MemoryRouter>,
    );
    fireEvent.change(screen.getByLabelText("OpenRouter 模型名称"), {
      target: { value: "my/model" },
    });
    await act(async () =>
      pending.resolve({
        provider: "openrouter",
        model: "old/model",
        hasApiKey: true,
      }),
    );
    expect((screen.getByLabelText("OpenRouter 模型名称") as HTMLInputElement).value).toBe("my/model");
  });
  it("本地与云端模型草稿分别保留", async () => {
    vi.mocked(SettingsService.load).mockResolvedValue(null);
    render(
      <MemoryRouter>
        <Home />
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.queryByRole("status")).toBe(null));
    fireEvent.change(screen.getByLabelText("OpenRouter 模型名称"), {
      target: { value: "my/cloud" },
    });
    fireEvent.click(screen.getByRole("button", { name: "本地 Ollama" }));
    expect(
      (screen.getByLabelText("Ollama 模型名称") as HTMLInputElement).value,
    ).toBe("");
    fireEvent.change(screen.getByLabelText("Ollama 模型名称"), {
      target: { value: "llama3.2" },
    });
    fireEvent.click(screen.getByRole("button", { name: "OpenRouter" }));
    expect((screen.getByLabelText("OpenRouter 模型名称") as HTMLInputElement).value).toBe("my/cloud");
    fireEvent.click(screen.getByRole("button", { name: "本地 Ollama" }));
    expect((screen.getByLabelText("Ollama 模型名称") as HTMLInputElement).value).toBe("llama3.2");
  });
  it("切换服务商会清空密钥，只有选中已配置的服务商才可留空保存", async () => {
    vi.mocked(SettingsService.load).mockResolvedValue({ provider: "gemini", model: "gemini-test", hasApiKey: true });
    vi.mocked(SettingsService.save).mockResolvedValue({ success: true });
    render(<MemoryRouter><Home /></MemoryRouter>);
    const geminiKey = await screen.findByLabelText("Gemini API Key") as HTMLInputElement;
    expect(geminiKey.value).toBe("");
    expect(geminiKey.placeholder).toContain("已配置");
    fireEvent.change(geminiKey, { target: { value: "gemini-draft-secret" } });
    fireEvent.click(screen.getByRole("button", { name: "OpenRouter" }));
    expect((screen.getByLabelText("OpenRouter API Key") as HTMLInputElement).value).toBe("");
    fireEvent.change(screen.getByLabelText("OpenRouter 模型名称"), { target: { value: "google/gemini-2.5-pro" } });
    fireEvent.click(screen.getByRole("button", { name: "保存并进入课堂" }));
    expect(screen.getByRole("alert").textContent).toContain("OpenRouter API Key");
    expect(SettingsService.save).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Google AI Studio" }));
    expect((screen.getByLabelText("Gemini API Key") as HTMLInputElement).value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "保存并进入课堂" }));
    await waitFor(() => expect(SettingsService.save).toHaveBeenCalledWith({ provider: "gemini", model: "gemini-test", apiKey: "" }));
    const cached = localStorage.getItem("professorai-settings-v2");
    expect(cached).toContain('"provider":"gemini"');
    expect(cached).not.toMatch(/gemini-draft-secret|"apiKey"/);
  });
});
it("画像接口失败不阻塞手工偏好", async () => {
  vi.mocked(getProfile).mockResolvedValue({
    nickname: "同学",
    major: "",
    language: "中文",
    difficulty: "",
    learning_style: "",
    strengths: "",
    weaknesses: "",
  });
  vi.mocked(getLearningProfile).mockRejectedValue(new Error("画像不可用"));
  render(
    <MemoryRouter>
      <ProfilePage />
    </MemoryRouter>,
  );
  await screen.findByRole("alert");
  expect((screen.getByLabelText("昵称") as HTMLInputElement).value).toBe(
    "同学",
  );
  expect(
    (screen.getByRole("button", { name: "保存学习偏好" }) as HTMLButtonElement)
      .disabled,
  ).toBe(false);
});
it("上传教材可移除并重新选择同一文件", () => {
  render(
    <MemoryRouter>
      <LectureInput />
    </MemoryRouter>,
  );
  const file = new File(["%PDF-test"], "教材.pdf", { type: "application/pdf" });
  const input = screen.getByLabelText("选择 PDF 教材");
  fireEvent.change(input, { target: { files: [file] } });
  expect(screen.getByText("教材.pdf")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "移除教材" }));
  expect(screen.queryByText("教材.pdf")).toBe(null);
  fireEvent.change(input, { target: { files: [file] } });
  expect(screen.getByText("教材.pdf")).toBeTruthy();
});
it("历史列表合并避免重复条目", () => {
  const item = { id: 1, title: "A", createdAt: "2026-10-07" };
  useHistoryStore.getState().addLecture(item);
  useHistoryStore.getState().addLecture(item);
  useHistoryStore.getState().setLectures([item]);
  expect(useHistoryStore.getState().lectures).toHaveLength(1);
});
it("生成请求互斥，失败保留上一轮练习及答案", async () => {
  vi.mocked(generatePractice).mockResolvedValueOnce(practice);
  await usePracticeStore.getState().generate(1);
  usePracticeStore.getState().answer(1, 1, "保留答案");
  const pending = deferred<typeof practice>();
  vi.mocked(generatePractice).mockReturnValue(pending.promise);
  const request = usePracticeStore.getState().generate(1);
  await usePracticeStore.getState().generate(1);
  expect(generatePractice).toHaveBeenCalledTimes(2);
  pending.reject(new Error("服务暂不可用"));
  await request;
  expect(usePracticeStore.getState().sessions[1].practice?.practice_id).toBe(
    11,
  );
  expect(usePracticeStore.getState().sessions[1].answers[1]).toBe("保留答案");
});

it("较早课程请求完成时不能覆盖新课程或关闭新课程加载状态", async () => {
  const older = deferred<LectureDetail>();
  const newer = deferred<LectureDetail>();
  vi.mocked(fetchLectureDetail)
    .mockReturnValueOnce(older.promise)
    .mockReturnValueOnce(newer.promise);
  const first = LectureService.load(1);
  const second = LectureService.load(2);
  const detail: LectureDetail = {
    id: 1,
    title: "A",
    markdown: "A",
    sections: [],
    chats: [],
    status: "completed",
    error: null,
    pdf_path: null,
    pdf_name: null,
    created_at: "2026-10-07",
  };
  older.resolve(detail);
  await first;
  expect(useLectureStore.getState().id).toBe(0);
  expect(useLectureStore.getState().detailLoading).toBe(true);
  newer.resolve({ ...detail, id: 2, title: "B" });
  await second;
  expect(useLectureStore.getState().id).toBe(2);
  expect(useLectureStore.getState().detailLoading).toBe(false);
});

it("切换阅读课程不会清除独立任务进度", async () => {
  const detail: LectureDetail = {
    id: 2, title: "B", markdown: "B", sections: [], chats: [], status: "completed",
    error: null, pdf_path: null, pdf_name: null, created_at: "2026-10-10",
  };
  vi.mocked(fetchLectureDetail).mockResolvedValue(detail);
  useTaskStore.getState().startTask("task-1");
  useTaskStore.getState().setSteps("task-1", ["需求", "教材", "大纲"]);
  useTaskStore.getState().advance("task-1", 1);
  await LectureService.load(2);
  expect(useLectureStore.getState().id).toBe(2);
  expect(useTaskStore.getState().tasksById["task-1"].completedCount).toBe(2);
});

it("终审未完成提示随课程恢复，实时进度和阅读区只显示一次", async () => {
  const reviewWarning = "讲义已生成，终审未完成";
  const detail: LectureDetail = {
    id: 2, title: "B", markdown: "保留的讲义正文", sections: [], chats: [], status: "completed",
    error: null, review_warning: reviewWarning, pdf_path: null, pdf_name: null, created_at: "2026-10-10",
  };
  vi.mocked(fetchLectureDetail).mockResolvedValueOnce(detail).mockResolvedValueOnce({
    ...detail, id: 3, markdown: "另一门课程正文", review_warning: null,
  });
  useLectureStore.getState().clear();
  useTaskStore.getState().startTask("review-task");
  useTaskStore.getState().setStatus("review-task", "completed", { lectureId: detail.id, reviewWarning });
  render(<MemoryRouter><LectureProgress /><MarkdownViewer /></MemoryRouter>);
  expect(screen.getByText(reviewWarning)).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();

  await act(async () => { await LectureService.load(detail.id); });
  expect(screen.getAllByText(reviewWarning)).toHaveLength(1);
  expect(screen.getByText(detail.markdown)).toBeTruthy();

  act(() => { useTaskStore.getState().dismissCurrentTask(); });
  expect(screen.getByText(reviewWarning)).toBeTruthy();
  await act(async () => { await LectureService.load(3); });
  expect(screen.queryByText(reviewWarning)).toBeNull();
});

it("从侧栏切换并恢复课程时只显示该课程的终审提示", async () => {
  const warning = "讲义已生成，终审未完成";
  const courseA: LectureDetail = {
    id: 1, title: "课程 A", markdown: "# 讲义 A", status: "completed", error: null,
    review_warning: warning, pdf_path: null, pdf_name: null, created_at: "2026-12-02",
    sections: [], chats: [],
  };
  const courseB = { ...courseA, id: 2, title: "课程 B", markdown: "# 讲义 B", review_warning: null };
  const pending = deferred<LectureDetail>();
  vi.mocked(SettingsService.load).mockResolvedValue(null);
  vi.mocked(fetchLectureDetail).mockImplementation(async (id) => id === 1 ? courseA : pending.promise);
  vi.mocked(fetchLectureLibrary).mockResolvedValue({
    items: [courseA, courseB].map(({ id, title, status, created_at }) => ({
      id, title, status, created_at, lifecycle: "active", archived_at: null, deleted_at: null,
      lifecycle_revision: 0, allowed_actions: ["archive", "trash"], blocked_reason: null,
    })),
    next_cursor: null, counts: { active: 2, archived: 0, trash: 0 },
  });
  useLectureStore.getState().clear();
  useHistoryStore.getState().selectLecture(courseA.id);
  useTaskStore.getState().startTask("review-a");
  useTaskStore.getState().setStatus("review-a", "completed", { lectureId: courseA.id, reviewWarning: warning });

  const view = render(<MemoryRouter><LecturePage /></MemoryRouter>);
  await screen.findByRole("heading", { name: "讲义 A" });
  expect(screen.getAllByText(warning)).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: /^课程 B/ }));
  expect(screen.queryByText(warning)).toBeNull();
  await act(async () => pending.resolve(courseB));
  await screen.findByRole("heading", { name: "讲义 B" });
  expect(screen.queryByText(warning)).toBeNull();

  view.unmount();
  useLectureStore.getState().clear();
  await useHistoryStore.persist.rehydrate();
  await useTaskStore.persist.rehydrate();
  render(<MemoryRouter><LecturePage /></MemoryRouter>);
  await screen.findByRole("heading", { name: "讲义 B" });
  expect(screen.queryByText(warning)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^课程 A/ }));
  await screen.findByRole("heading", { name: "讲义 A" });
  expect(screen.getAllByText(warning)).toHaveLength(1);
});

it("刷新后查询并重新订阅仍在运行的任务", async () => {
  vi.mocked(fetchLectureTask).mockResolvedValue({
    task_id: "saved-task", lecture_id: null, status: "running", error: null,
  });
  let handlers!: Parameters<typeof subscribeLectureProgress>[1];
  vi.mocked(subscribeLectureProgress).mockImplementation((_id, value) => {
    handlers = value;
    return vi.fn();
  });
  useTaskStore.getState().startTask("saved-task");
  const restore = LectureService.restoreTasks();
  await waitFor(() => expect(subscribeLectureProgress).toHaveBeenCalledWith("saved-task", expect.any(Object)));
  handlers.onInit(["需求", "教材"]);
  handlers.onStep(0);
  vi.mocked(fetchLectureLibrary).mockResolvedValue({ items: [{ id: 3, title: "恢复课程", status: "completed", lifecycle: "active", created_at: "2026-10-10T00:00:00Z", archived_at: null, deleted_at: null, lifecycle_revision: 0, allowed_actions: ["archive", "trash"], blocked_reason: null }], next_cursor: null, counts: { active: 1, archived: 0, trash: 0 } });
  handlers.onResult({ id: 3, title: "恢复课程", markdown: "正文", pdf_path: null, pdf_name: null, created_at: "2026-10-10" });
  await restore;
  expect(useTaskStore.getState().tasksById["saved-task"].status).toBe("completed");
  expect(useTaskStore.getState().tasksById["saved-task"].completedCount).toBe(1);
  expect(useHistoryStore.getState().lectures[0].id).toBe(3);
});
