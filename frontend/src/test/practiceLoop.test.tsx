import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import {
  fetchLecturePractice,
  generatePractice,
  savePracticeAnswers,
  submitPractice,
} from "../api/practice";
import PracticePage from "../pages/PracticePage";
import { useHistoryStore } from "../store/historyStore";
import { useLectureStore } from "../store/lectureStore";
import { usePracticeStore } from "../store/practiceStore";
import { useSettingsStore } from "../store/settingsStore";

vi.mock("../api/practice", () => ({
  fetchLecturePractice: vi.fn(),
  generatePractice: vi.fn(),
  savePracticeAnswers: vi.fn(),
  submitPractice: vi.fn(),
}));
vi.mock("../services/settingsService", () => ({
  default: { load: vi.fn(async () => ({ provider: "openrouter", model: "", hasApiKey: false })), save: vi.fn() },
}));

beforeEach(() => {
  vi.clearAllMocks();
  useLectureStore.getState().setLecture(15, "概率论", "# 概率论", [], "completed");
  useHistoryStore.getState().selectLecture(15);
  usePracticeStore.setState({ sessions: {} });
  useSettingsStore.getState().update({ provider: "openrouter", model: "", hasApiKey: false });
});

describe("无 API Key 课后练习持久化与外部批改闭环", () => {
  it("打开练习页自动加载已存题目，无密钥时保存作答待外部批改，批改后可自动刷新成绩单", async () => {
    vi.mocked(fetchLecturePractice).mockResolvedValueOnce({
      lecture_id: 15,
      history: [],
      latest: {
        practice_id: 301,
        status: "generated",
        total_score: 0,
        passed: false,
        explanation: "",
        created_at: "2026-12-05T06:00:00Z",
        questions: [
          {
            id: 1001,
            difficulty: "easy",
            knowledge_point: "条件概率",
            question: "写出条件概率定义。",
            student_answer: null,
          },
        ],
      },
    });
    vi.mocked(savePracticeAnswers).mockResolvedValueOnce({
      success: true,
      practice_id: 301,
      status: "pending_review",
    });

    render(
      <MemoryRouter>
        <PracticePage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("写出条件概率定义。")).toBeTruthy();
    });

    const input = screen.getByLabelText("第 1 题答案") as HTMLTextAreaElement;
    fireEvent.change(input, { target: { value: "P(A|B)=P(AB)/P(B)" } });

    const saveBtn = screen.getByRole("button", { name: "保存答案（交由外部大脑批改）" });
    fireEvent.click(saveBtn);

    await waitFor(() => {
      expect(savePracticeAnswers).toHaveBeenCalledWith({
        practice_id: 301,
        answers: [{ question_id: 1001, answer: "P(A|B)=P(AB)/P(B)" }],
      });
      expect(screen.getByText(/答案已保存，可在 Codex \/ AGY 中让助教批改/)).toBeTruthy();
    });

    // Simulate MCP submitting grades and triggering forced silent reload
    vi.mocked(fetchLecturePractice).mockResolvedValueOnce({
      lecture_id: 15,
      history: [],
      latest: {
        practice_id: 301,
        status: "submitted",
        total_score: 92,
        passed: true,
        explanation: "掌握扎实",
        created_at: "2026-12-05T06:00:00Z",
        questions: [
          {
            id: 1001,
            difficulty: "easy",
            knowledge_point: "条件概率",
            question: "写出条件概率定义。",
            student_answer: "P(A|B)=P(AB)/P(B)",
            score: 92,
            explanation: "公式准确",
            reference_answer: "当 P(B)>0 时，P(A|B)=P(AB)/P(B)",
          },
        ],
      },
    });

    await act(async () => {
      await usePracticeStore.getState().loadLatest(15, { silent: true, force: true });
    });

    await waitFor(() => {
      expect(screen.getByText("本轮练习已通过")).toBeTruthy();
      expect(screen.getByText("92 分")).toBeTruthy();
      expect(screen.getByText("公式准确")).toBeTruthy();
    });
    expect(generatePractice).not.toHaveBeenCalled();
    expect(submitPractice).not.toHaveBeenCalled();
  });

  it("pending_review 状态下用户正在修改答案时，静默刷新不会覆盖未保存的输入草稿", async () => {
    vi.mocked(fetchLecturePractice)
      .mockResolvedValueOnce({
        lecture_id: 15,
        history: [],
        latest: {
          practice_id: 402,
          status: "pending_review",
          total_score: 0,
          passed: false,
          explanation: "",
          created_at: "2026-12-06T06:00:00Z",
          questions: [
            {
              id: 2001,
              difficulty: "easy",
              knowledge_point: "贝叶斯",
              question: "写出贝叶斯公式。",
              student_answer: "旧版已保存答案",
            },
          ],
        },
      })
      .mockResolvedValueOnce({
        lecture_id: 15,
        history: [],
        latest: {
          practice_id: 402,
          status: "pending_review",
          total_score: 0,
          passed: false,
          explanation: "",
          created_at: "2026-12-06T06:00:00Z",
          questions: [
            {
              id: 2001,
              difficulty: "easy",
              knowledge_point: "贝叶斯",
              question: "写出贝叶斯公式。",
              student_answer: "旧版已保存答案",
            },
          ],
        },
      });

    render(
      <MemoryRouter>
        <PracticePage />
      </MemoryRouter>,
    );

    const textarea = (await screen.findByLabelText("第 1 题答案")) as HTMLTextAreaElement;
    expect(textarea.value).toBe("旧版已保存答案");

    // User modifies the answer locally before clicking "更新已保存答案"
    fireEvent.change(textarea, { target: { value: "新版修改中的草稿" } });
    expect(textarea.value).toBe("新版修改中的草稿");

    // A silent background refresh arrives while status is still pending_review
    await act(async () => {
      await usePracticeStore.getState().loadLatest(15, { silent: true, force: true });
    });

    expect(textarea.value).toBe("新版修改中的草稿");
  });

  it("未配置网页模型时禁用生成练习按钮，配置后恢复可用", async () => {
    vi.mocked(fetchLecturePractice).mockResolvedValueOnce({
      lecture_id: 15,
      history: [],
      latest: null,
    });

    render(
      <MemoryRouter>
        <PracticePage />
      </MemoryRouter>,
    );

    const generateBtn = (await screen.findByRole("button", { name: "生成练习" })) as HTMLButtonElement;
    expect(generateBtn.disabled).toBe(true);

    act(() => {
      useSettingsStore.getState().update({
        provider: "openrouter",
        model: "google/gemini-2.5-pro",
        hasApiKey: true,
      });
    });

    await waitFor(() => {
      expect(generateBtn.disabled).toBe(false);
    });
  });

  it("保存答案进行中收到外部批改强制刷新时排队等待并在保存结束后自动拉取成绩单", async () => {
    let resolveSave!: (value: { success: boolean; practice_id: number; status: string }) => void;
    const pendingSave = new Promise<{ success: boolean; practice_id: number; status: string }>((resolve) => {
      resolveSave = resolve;
    });

    usePracticeStore.setState({
      sessions: {
        15: {
          practice: {
            practice_id: 505,
            questions: [
              { id: 3001, difficulty: "easy", knowledge_point: "期望", question: "定义数学期望。" },
            ],
          },
          answers: { 3001: "加权平均" },
          status: "generated",
          loaded: true,
          busy: null,
          error: "",
        },
      },
    });
    vi.mocked(savePracticeAnswers).mockReturnValueOnce(pendingSave);
    vi.mocked(fetchLecturePractice).mockResolvedValueOnce({
      lecture_id: 15,
      history: [],
      latest: {
        practice_id: 505,
        status: "submitted",
        total_score: 88,
        passed: true,
        explanation: "批改已完成",
        created_at: "2026-12-06T06:00:00Z",
        questions: [
          {
            id: 3001,
            difficulty: "easy",
            knowledge_point: "期望",
            question: "定义数学期望。",
            student_answer: "加权平均",
            score: 88,
            explanation: "正确",
            reference_answer: "E[X]=sum x P(X=x)",
          },
        ],
      },
    });

    const savePromise = usePracticeStore.getState().saveForExternalReview(15);
    expect(usePracticeStore.getState().sessions[15]?.busy).toBe("save");

    // Forced reload arrives from SSE practice_graded while save is still busy
    await usePracticeStore.getState().loadLatest(15, { silent: true, force: true });
    expect(fetchLecturePractice).not.toHaveBeenCalled();

    // Save settles -> queued forced reload drains automatically and loads graded result
    resolveSave({ success: true, practice_id: 505, status: "pending_review" });
    await savePromise;

    await waitFor(() => {
      expect(fetchLecturePractice).toHaveBeenCalledTimes(1);
      expect(usePracticeStore.getState().sessions[15]?.status).toBe("submitted");
      expect(usePracticeStore.getState().sessions[15]?.result?.score).toBe(88);
    });
  });
});
