import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import LectureInput from "../components/lecture/lectureInput";
import LectureService from "../services/lectureService";
import { useLectureStore } from "../store/lectureStore";
import { useSettingsStore } from "../store/settingsStore";
import { teachingPrompt, teachingTemplates, TEMPLATE_PREFIX } from "../teachingTemplates";

beforeEach(() => {
  useLectureStore.getState().clear();
  useSettingsStore.getState().update({ apiKey: "", model: "test-model", local: true });
});
afterEach(() => vi.restoreAllMocks());
const show = () => render(<MemoryRouter><LectureInput /></MemoryRouter>);
const choose = () => fireEvent.change(screen.getByLabelText("教学模板"), { target: { value: "relational-algebra" } });

describe("课程教学模板", () => {
  it("自由主题保持原行为，模板可不填写补充要求并展示完整目标和顺序", () => {
    show();
    expect(screen.getByRole("button", { name: "生成课程" }).hasAttribute("disabled")).toBe(true);
    choose();
    expect(screen.getByRole("button", { name: "生成课程" }).hasAttribute("disabled")).toBe(false);
    expect(screen.getByText(/未添加课件时使用/)).toBeTruthy();
    expect(screen.getByText("什么是 θ-comparable？")).toBeTruthy();
    expect(teachingTemplates[0].goals).toHaveLength(26);
    expect(teachingTemplates[0].course_order).toHaveLength(19);
  });

  it("通过原 prompt 传递模板 ID、版本和补充要求，失败保留选择和草稿", async () => {
    const start = vi.spyOn(LectureService, "start").mockRejectedValue(new Error("暂不可用"));
    show();
    choose();
    fireEvent.change(screen.getByLabelText("学习主题"), { target: { value: "多追踪表格变化" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "生成课程" })));
    expect(start).toHaveBeenCalledWith(teachingPrompt("relational-algebra", "多追踪表格变化"), undefined, "", "test-model", true);
    expect((screen.getByLabelText("教学模板") as HTMLSelectElement).value).toBe("relational-algebra");
    expect((screen.getByLabelText("学习主题") as HTMLTextAreaElement).value).toBe("多追踪表格变化");
    const payload = JSON.parse(start.mock.calls[0][0].slice(TEMPLATE_PREFIX.length));
    expect(payload).toEqual({ template_id: "relational-algebra", template_version: 1, request: "多追踪表格变化" });
  });

  it("取消模板保留输入和 PDF", () => {
    show();
    fireEvent.change(screen.getByLabelText("学习主题"), { target: { value: "我的草稿" } });
    choose();
    const pdf = new File(["%PDF-test"], "DB03.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("选择 PDF 教材"), { target: { files: [pdf] } });
    expect(screen.getByText(/^将优先使用上传课件/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("教学模板"), { target: { value: "" } });
    expect((screen.getByLabelText("学习主题") as HTMLTextAreaElement).value).toBe("我的草稿");
    expect(screen.getByText("DB03.pdf")).toBeTruthy();
    expect(teachingPrompt("", " 普通需求 ")).toBe("普通需求");
  });

  it("生成期间锁定模板，未知模板不能静默改成自由主题", () => {
    show();
    act(() => useLectureStore.getState().setLoading(true));
    expect(screen.getByLabelText("教学模板").hasAttribute("disabled")).toBe(true);
    expect(() => teachingPrompt("unknown", "需求")).toThrow("不可用");
  });
});
