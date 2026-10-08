import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Paperclip, X, Sparkles, LoaderCircle, ArrowUp } from "lucide-react";
import { useSettingsStore } from "../../store/settingsStore";
import { useLectureStore } from "../../store/lectureStore";
import LectureService from "../../services/lectureService";
import { teachingPrompt, teachingTemplates } from "../../teachingTemplates";
export default function LectureInput() {
  const [prompt, setPrompt] = useState("");
  const [templateId, setTemplateId] = useState("");
  const template = teachingTemplates.find((item) => item.id === templateId);
  const [pdf, setPDF] = useState<File>();
  const [error, setError] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const settings = useSettingsStore((state) => state.settings);
  const loading = useLectureStore((state) => state.loading);
  function removePDF() {
    setPDF(undefined);
    if (fileInput.current) fileInput.current.value = "";
  }
  async function start() {
    if (useLectureStore.getState().loading || (!prompt.trim() && !template)) return;
    if (!settings.model.trim()) {
      setError("请先在模型设置中选择模型。");
      return;
    }
    // Saved server credentials are restored by the settings page; never assume a blank key is configured.
    if (!settings.local && !settings.apiKey.trim()) {
      setError("请先在模型设置中读取或填写 API Key。");
      return;
    }
    setError("");
    try {
      await LectureService.start(
        teachingPrompt(templateId, prompt),
        pdf,
        settings.apiKey,
        settings.model,
        settings.local,
      );
      setPrompt("");
      removePDF();
    } catch {
      /* The progress panel retains the generation error. */
    }
  }
  return (
    <section className="lectureInputWrapper">
      <div className="lectureInputCard">
        <div className="composerTop">
          <span>
            <Sparkles size={16} />
            开始新的学习
          </span>
          <Link to="/" title={settings.model || "配置模型"}>
            {settings.model || "配置模型"}
          </Link>
        </div>
        <div className="teachingTemplateRow">
          <label htmlFor="teaching-template">教学模板</label>
          <select id="teaching-template" value={templateId} disabled={loading}
            onChange={(event) => setTemplateId(event.target.value)}>
            <option value="">自由主题</option>
            {teachingTemplates.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
          </select>
        </div>
        {template && <details className="teachingTemplatePreview">
          <summary>{template.description} · 查看教学要求</summary>
          <div className="teachingTemplateDetails">
            <p>{template.student}</p>
            <p>{template.method}</p>
            <p>{template.classroom_style}</p>
            <h3>课程顺序</h3>
            <ol>{template.course_order.map((topic) => <li key={topic}>{topic}</li>)}</ol>
            <h3>教学目标</h3>
            <ul>{template.goals.map((goal) => <li key={goal.id}>{goal.text}</li>)}</ul>
            <h3>首次术语格式</h3>
            <p>{template.terms[0].english}（{template.terms[0].chinese}，{template.terms[0].japanese}）：{template.terms[0].explanation}</p>
            <p>不展开：{template.avoid.join("、")}。完整模板要求会随课程保存。</p>
          </div>
        </details>}
        {template && <p className="teachingTemplateHint">
          {pdf ? "将优先使用上传课件中的表格与例子。" : "未添加课件时使用明确标注的自拟例子。"}
          长课按教学单元生成，请留出等待时间。
        </p>}
        <textarea
          className="lecturePrompt"
          aria-label="学习主题"
          placeholder={template ? "本次补充要求（选填），例如：多追踪 Projection 与 Selection 的表格变化…" : "今天想学什么？例如：用直观的例子解释贝叶斯定理…"}
          value={prompt}
          disabled={loading}
          onChange={(e) => setPrompt(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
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
                if (file.size > 20 * 1024 * 1024) {
                  setError("PDF 不能超过 20MB。");
                  e.target.value = "";
                  return;
                }
                setError("");
                setPDF(file);
              }}
            />
            <button
              className="secondaryButton uploadButton"
              disabled={loading}
              onClick={() => fileInput.current?.click()}
            >
              <Paperclip size={16} />
              <span>添加教材</span>
            </button>
            {pdf && (
              <span className="attachment">
                <span title={pdf.name}>{pdf.name}</span>
                <button
                  className="iconButton"
                  aria-label="移除教材"
                  disabled={loading}
                  onClick={removePDF}
                >
                  <X size={14} />
                </button>
              </span>
            )}
          </div>
          <button
            className="lectureButton"
            aria-label={loading ? "正在生成课程" : "生成课程"}
            disabled={loading || (!prompt.trim() && !template)}
            onClick={() => void start()}
          >
            {loading ? (
              <LoaderCircle size={19} className="spin" />
            ) : (
              <ArrowUp size={20} />
            )}
          </button>
        </div>
        {error && (
          <p className="notice error" role="alert">
            {error} <Link to="/">前往设置</Link>
          </p>
        )}
      </div>
    </section>
  );
}
