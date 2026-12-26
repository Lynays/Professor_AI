import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Paperclip, X, Plus, LoaderCircle, ArrowUp, ChevronDown, ChevronUp } from "lucide-react";
import { useSettingsStore } from "../../store/settingsStore";
import { useTaskStore } from "../../store/taskStore";
import { useComposerStore } from "../../store/composerStore";
import LectureService from "../../services/lectureService";
import { teachingPrompt, universalTeachingStyle } from "../../teachingTemplates";

export default function LectureInput({ hasLecture = false }: { hasLecture?: boolean }) {
  const mode = useComposerStore((state) => state.mode);
  const templateId = useComposerStore((state) => state.templateId);
  const topic = useComposerStore((state) => state.topic);
  const customPrompt = useComposerStore((state) => state.customPrompt);
  const composer = useComposerStore.getState();
  const prompt = mode === "template" ? topic : customPrompt;
  const setPrompt = mode === "template" ? composer.setTopic : composer.setCustomPrompt;
  const template = mode === "template" ? universalTeachingStyle : undefined;
  const [expanded, setExpanded] = useState(!hasLecture);
  const prevHasLecture = useRef(hasLecture);
  const fieldsId = useId();
  const [pdf, setPDF] = useState<File>();
  const [error, setError] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const settings = useSettingsStore((state) => state.settings);
  const loading = useTaskStore((state) => state.submitting || state.activeTaskIds.length > 0);

  // Auto-collapse when a lecture opens so the reading canvas claims maximum screen height;
  // auto-expand when returning to an empty studio canvas.
  useEffect(() => {
    if (prevHasLecture.current !== hasLecture) {
      prevHasLecture.current = hasLecture;
      setExpanded(!hasLecture);
    }
  }, [hasLecture]);

  useEffect(() => {
    if (!hasLecture || !expanded) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setExpanded(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [hasLecture, expanded]);

  function removePDF() {
    setPDF(undefined);
    if (fileInput.current) fileInput.current.value = "";
  }

  async function start() {
    const taskState = useTaskStore.getState();
    if (taskState.submitting || taskState.activeTaskIds.length > 0 || !prompt.trim()) return;
    if (!settings.model.trim()) {
      setError("请先在模型设置中选择模型。");
      return;
    }
    setError("");
    try {
      await LectureService.start(
        mode === "template" ? teachingPrompt(templateId, prompt) : prompt,
        pdf,
        settings.model,
        settings.provider,
      );
      useComposerStore.getState().clearDraft(mode);
      removePDF();
    } catch {
      /* The progress panel retains the generation error. */
    }
  }

  return (
    <section
      className={`lectureInputWrapper${!hasLecture ? " isStudioMode" : ""}${!expanded ? " isCollapsed" : ""}`}
    >
      <div className="lectureInputCard">
        <div className="composerTop">
          <span>
            <Plus size={15} />
            开始新的学习
          </span>
          <Link to="/" title={settings.model || "配置模型"}>
            {settings.model || "配置模型"}
          </Link>
          <button
            type="button"
            className="secondaryButton composerToggle"
            aria-expanded={expanded}
            aria-controls={fieldsId}
            onClick={() => setExpanded((open) => !open)}
          >
            {expanded ? (
              <ChevronDown size={14} aria-hidden="true" />
            ) : (
              <ChevronUp size={14} aria-hidden="true" />
            )}
            {expanded ? "收起输入栏" : "展开输入栏"}
          </button>
        </div>

        <div id={fieldsId} className="lectureInputFields" hidden={!expanded}>
          <div className="teachingTemplateRow">
            <label htmlFor="teaching-template">授课方式</label>
            <select
              id="teaching-template"
              value={mode === "template" ? templateId : ""}
              disabled={loading}
              onChange={(event) => {
                if (event.target.value) {
                  useComposerStore.getState().setTemplateId(event.target.value);
                  useComposerStore.getState().setMode("template");
                } else {
                  useComposerStore.getState().setMode("custom");
                }
              }}
            >
              <option value={universalTeachingStyle.id}>教授式教学模板 · 自动适配主题</option>
              <option value="">自定义 Prompt · 使用自己的要求</option>
            </select>
          </div>
          {template && (
            <details className="teachingTemplatePreview">
              <summary>从问题出发，讲清为什么 · 查看教学方式</summary>
              <div className="teachingTemplateDetails">
                <p>{template.student}</p>
                <p>{template.method}</p>
                <p>{template.classroom_style}</p>
                <h3>随主题自动填充</h3>
                <p>
                  根据你输入的主题和教材生成专业角色、学生背景、教学目标、课程顺序、术语和六个教学单元。不会固定讲关系代数。
                </p>
                <h3>每个知识点的讲解方式</h3>
                <ol>
                  {template.explanation_steps.map((step) => (
                    <li key={step}>{step}</li>
                  ))}
                </ol>
                <h3>首次术语格式</h3>
                <p>{template.terminology_rule}</p>
                <p>{template.description}。完整教学要求和本次课程规划会随课程保存。</p>
              </div>
            </details>
          )}
          {template && (
            <p className="teachingTemplateHint">
              {pdf
                ? "将优先使用上传课件中的表格与例子。刷新页面后需重新选择 PDF。"
                : "未添加课件时使用明确标注的自拟例子。"}
              输入任何学习主题即可，目标与大纲会自动适配。长课按单元生成，请留出等待时间。
            </p>
          )}
          {!template && (
            <p className="teachingTemplateHint">
              直接输入你的完整 Prompt，可自行指定角色、学生背景、授课方法、范围和长度。
            </p>
          )}
          <textarea
            className="lecturePrompt"
            aria-label="学习主题"
            placeholder={
              mode === "template"
                ? "今天想学什么？例如：SQL 查询基础，重点讲清 JOIN 与 GROUP BY。也可以补充你的基础和要求…"
                : "输入你自己的完整 Prompt：学习主题、角色、学生背景、教学目标与授课要求…"
            }
            value={prompt}
            disabled={loading}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void start();
              }
            }}
          />
          <div className="composerBottom">
            <div className="attachmentArea">
              <input
                type="file"
                aria-label="选择 PDF 教材"
                hidden
                accept=".pdf,application/pdf"
                ref={fileInput}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (!file) return;
                  if (!/\.pdf$/i.test(file.name)) {
                    setError("请上传 PDF 文件。");
                    e.target.value = "";
                    return;
                  }
                  setError("");
                  setPDF(file);
                }}
              />
              <button
                type="button"
                className="secondaryButton uploadButton"
                disabled={loading}
                onClick={() => fileInput.current?.click()}
              >
                <Paperclip size={14} />
                <span>添加教材</span>
              </button>
              {pdf && (
                <span className="attachment">
                  <span title={pdf.name}>{pdf.name}</span>
                  <button
                    type="button"
                    className="iconButton"
                    aria-label="移除教材"
                    disabled={loading}
                    onClick={removePDF}
                  >
                    <X size={13} />
                  </button>
                </span>
              )}
            </div>
            <button
              type="button"
              className="lectureButton"
              aria-label={loading ? "正在生成课程" : "生成课程"}
              disabled={loading || !prompt.trim()}
              onClick={() => void start()}
            >
              {loading ? <LoaderCircle size={17} className="spin" /> : <ArrowUp size={18} />}
            </button>
          </div>
          {error && (
            <p className="notice error" role="alert">
              {error} <Link to="/">前往设置</Link>
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
