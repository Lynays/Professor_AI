import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import LectureInput from "../components/lecture/lectureInput";
import LectureService from "../services/lectureService";
import { useLectureStore } from "../store/lectureStore";
import { useTaskStore } from "../store/taskStore";
import { useComposerStore } from "../store/composerStore";
import { useSettingsStore } from "../store/settingsStore";
import { teachingPrompt, universalTeachingStyle, TEMPLATE_PREFIX } from "../teachingTemplates";

beforeEach(() => {
  useLectureStore.getState().clear();
  useComposerStore.setState({ mode: "template", templateId: universalTeachingStyle.id, topic: "", customPrompt: "", draftRevision: 0 });
  useSettingsStore.getState().update({ provider: "ollama", model: "test-model", hasApiKey: false });
});
afterEach(() => vi.restoreAllMocks());
const show = () => render(<MemoryRouter><LectureInput /></MemoryRouter>);
const mode = (value: string) => fireEvent.change(screen.getByLabelText("授课方式"), { target: { value } });
const topic = (value: string) => fireEvent.change(screen.getByLabelText("学习主题"), { target: { value } });

describe("可选的通用教学方式", () => {
  it("默认模板适配主题，空主题不能生成，没有固定关系代数选项", () => {
    show();
    expect((screen.getByLabelText("授课方式") as HTMLSelectElement).value).toBe("universal-teaching");
    expect(screen.getByRole("button", { name: "生成课程" }).hasAttribute("disabled")).toBe(true);
    expect(screen.queryByRole("option", { name: /Relational Algebra/ })).toBe(null);
    topic("微积分");
    expect(screen.getByRole("button", { name: "生成课程" }).hasAttribute("disabled")).toBe(false);
    expect(screen.getByText(/根据你输入的主题和教材生成/)).toBeTruthy();
  });

  it("模板模式通过原 prompt 提交 SQL 主题，失败保留草稿", async () => {
    const start = vi.spyOn(LectureService, "start").mockRejectedValue(new Error("暂不可用"));
    show(); topic("SQL 查询基础，重点解释 JOIN");
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "生成课程" })));
    expect(start).toHaveBeenCalledWith(teachingPrompt(universalTeachingStyle.id, "SQL 查询基础，重点解释 JOIN"), undefined, "test-model", "ollama");
    expect((screen.getByLabelText("学习主题") as HTMLTextAreaElement).value).toBe("SQL 查询基础，重点解释 JOIN");
    const payload = JSON.parse(start.mock.calls[0][0].slice(TEMPLATE_PREFIX.length));
    expect(payload).toEqual({ template_id: "universal-teaching", template_version: 1, request: "SQL 查询基础，重点解释 JOIN" });
  });

  it("自定义模式原样提交完整要求，不注入通用模板", async () => {
    const start = vi.spyOn(LectureService, "start").mockRejectedValue(new Error("暂不可用"));
    show(); mode(""); topic("请以历史教师身份，用英文讲解文艺复兴，长度500字。");
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "生成课程" })));
    expect(start.mock.calls[0][0]).toBe("请以历史教师身份，用英文讲解文艺复兴，长度500字。");
    expect(screen.getByText(/直接输入你的完整 Prompt/)).toBeTruthy();
  });

  it("刷新后可以用已保存的 Gemini 配置发起课程", async () => {
    useSettingsStore.getState().update({ provider: "gemini", model: "gemini-test", hasApiKey: true });
    const start = vi.spyOn(LectureService, "start").mockResolvedValue(undefined);
    await useSettingsStore.persist.rehydrate();
    show(); mode(""); topic("请讲解函数。");
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "生成课程" })));
    expect(start).toHaveBeenCalledWith("请讲解函数。", undefined, "gemini-test", "gemini");
  });

  it("模式切换保留主题和 PDF，切回模板按现有主题填充", () => {
    show(); topic("我的 SQL 课程");
    const pdf = new File(["%PDF-test"], "SQL.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("选择 PDF 教材"), { target: { files: [pdf] } });
    mode("");
    expect((screen.getByLabelText("学习主题") as HTMLTextAreaElement).value).toBe("");
    topic("我自己的教学要求");
    expect(screen.getByText("SQL.pdf")).toBeTruthy();
    mode(universalTeachingStyle.id);
    expect(screen.getByText(/^将优先使用上传课件/)).toBeTruthy();
    expect((screen.getByLabelText("学习主题") as HTMLTextAreaElement).value).toBe("我的 SQL 课程");
    mode("");
    expect((screen.getByLabelText("学习主题") as HTMLTextAreaElement).value).toBe("我自己的教学要求");
  });

  it("生成期间锁定模式和主题；未知模板不能静默回退", () => {
    show(); act(() => useTaskStore.getState().beginSubmission());
    expect(screen.getByLabelText("授课方式").hasAttribute("disabled")).toBe(true);
    expect(screen.getByLabelText("学习主题").hasAttribute("disabled")).toBe(true);
    expect(() => teachingPrompt("unknown", "需求")).toThrow("不可用");
  });
});
