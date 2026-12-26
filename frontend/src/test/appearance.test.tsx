import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import ThemeSwitcher from "../components/ui/ThemeSwitcher";
import FontSizeControl from "../components/ui/FontSizeControl";
import Home from "../pages/Home";
import PracticePage from "../pages/PracticePage";
import SettingsService from "../services/settingsService";
import {
  APPEARANCE_KEY,
  READING_SIZE_KEY,
  readAppearance,
  readReadingSize,
  useAppearanceStore,
} from "../store/appearanceStore";
import { useSettingsStore } from "../store/settingsStore";
import { useLectureStore } from "../store/lectureStore";
import { useHistoryStore } from "../store/historyStore";
import { usePracticeStore } from "../store/practiceStore";

vi.mock("../services/settingsService", () => ({
  default: { load: vi.fn(), save: vi.fn() },
}));

beforeEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
  useAppearanceStore.getState().setTheme("cashmere");
  useAppearanceStore.getState().setReadingSize("md");
  useSettingsStore.getState().update({ provider: "openrouter", model: "", hasApiKey: false });
  useLectureStore.getState().clear();
  useHistoryStore.getState().clear();
  usePracticeStore.setState({ sessions: {} });
  vi.mocked(SettingsService.load).mockResolvedValue(null);
});
afterEach(() => vi.restoreAllMocks());

describe("可切换的学习氛围与阅读字号", () => {
  it("辰砂为默认，切换夜读即应用并保存，可随时还原", () => {
    render(<ThemeSwitcher />);
    expect(screen.getByRole("button", { name: "辰砂" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "夜读" }));
    expect(document.documentElement.dataset.theme).toBe("obsidian");
    expect(screen.getByRole("button", { name: "夜读" }).getAttribute("aria-pressed")).toBe("true");
    expect(window.localStorage.getItem(APPEARANCE_KEY)).toBe("obsidian");
    expect(readAppearance()).toBe("obsidian");
    fireEvent.click(screen.getByRole("button", { name: "辰砂" }));
    expect(document.documentElement.dataset.theme).toBe("cashmere");
    expect(readAppearance()).toBe("cashmere");
  });

  it("正文字号支持小/中/大切换并持久化记忆", () => {
    render(<FontSizeControl />);
    expect(screen.getByRole("button", { name: "中" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "大" }));
    expect(document.documentElement.dataset.readingSize).toBe("lg");
    expect(window.localStorage.getItem(READING_SIZE_KEY)).toBe("lg");
    expect(readReadingSize()).toBe("lg");
    fireEvent.click(screen.getByRole("button", { name: "小" }));
    expect(document.documentElement.dataset.readingSize).toBe("sm");
    expect(readReadingSize()).toBe("sm");
  });

  it.each([null, "unexpected-theme", "classic", "scholar", '{"theme":"obsidian"}'])(
    "无效或旧版偏好 %s 平滑回退到辰砂默认主题",
    (value) => {
      if (value === null) window.localStorage.removeItem(APPEARANCE_KEY);
      else window.localStorage.setItem(APPEARANCE_KEY, value);
      expect(readAppearance()).toBe("cashmere");
    },
  );

  it("浏览器禁止本地存储时仍能切换，不使页面崩溃", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("Storage blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("Storage blocked");
    });
    expect(readAppearance()).toBe("cashmere");
    render(<ThemeSwitcher />);
    fireEvent.click(screen.getByRole("button", { name: "夜读" }));
    expect(document.documentElement.dataset.theme).toBe("obsidian");
    expect(screen.getByRole("button", { name: "夜读" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("其他标签页更改或清除偏好时同步，其他存储事件不影响外观", () => {
    render(<ThemeSwitcher />);
    act(() =>
      window.dispatchEvent(
        new StorageEvent("storage", { key: APPEARANCE_KEY, newValue: "obsidian" }),
      ),
    );
    expect(document.documentElement.dataset.theme).toBe("obsidian");
    expect(screen.getByRole("button", { name: "夜读" }).getAttribute("aria-pressed")).toBe("true");
    act(() =>
      window.dispatchEvent(
        new StorageEvent("storage", { key: "another-setting", newValue: "cashmere" }),
      ),
    );
    expect(document.documentElement.dataset.theme).toBe("obsidian");
    act(() =>
      window.dispatchEvent(new StorageEvent("storage", { key: null, newValue: null })),
    );
    expect(document.documentElement.dataset.theme).toBe("cashmere");
  });

  it("切换保留模型草稿和输入焦点，不发送保存请求", async () => {
    render(
      <MemoryRouter>
        <Home />
      </MemoryRouter>,
    );
    await waitFor(() => expect(screen.queryByRole("status")).toBe(null));
    const model = screen.getByLabelText("OpenRouter 模型名称") as HTMLInputElement;
    fireEvent.change(model, { target: { value: "my/model-draft" } });
    model.focus();
    act(() => useAppearanceStore.getState().setTheme("obsidian"));
    expect(screen.getByLabelText("OpenRouter 模型名称")).toBe(model);
    expect(document.activeElement).toBe(model);
    fireEvent.click(screen.getByRole("button", { name: "辰砂" }));
    expect(model.value).toBe("my/model-draft");
    expect(SettingsService.save).not.toHaveBeenCalled();
  });

  it("练习页面切换不会重建输入框或丢失答案及课程", () => {
    useLectureStore.getState().setLecture(12, "函数", "# 函数", [], "completed");
    usePracticeStore.setState({
      sessions: {
        12: {
          practice: {
            practice_id: 21,
            questions: [
              { id: 81, question: "解释函数", difficulty: "easy", knowledge_point: "函数" },
            ],
          },
          answers: { 81: "已经写下的思考" },
          result: undefined,
          busy: null,
          error: "",
        },
      },
    });
    render(
      <MemoryRouter>
        <PracticePage />
      </MemoryRouter>,
    );
    const answer = screen.getByLabelText("第 1 题答案") as HTMLTextAreaElement;
    fireEvent.click(screen.getByRole("button", { name: "夜读" }));
    expect(screen.getByLabelText("第 1 题答案")).toBe(answer);
    expect(answer.value).toBe("已经写下的思考");
    expect(useLectureStore.getState().id).toBe(12);
    expect(usePracticeStore.getState().sessions[12].practice?.practice_id).toBe(21);
  });
});
