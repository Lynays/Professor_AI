import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Paperclip, X, Sparkles, LoaderCircle, ArrowUp } from "lucide-react";
import { useSettingsStore } from "../../store/settingsStore";
import { useLectureStore } from "../../store/lectureStore";
import LectureService from "../../services/lectureService";
export default function LectureInput() {
  const [prompt, setPrompt] = useState("");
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
    if (useLectureStore.getState().loading || !prompt.trim()) return;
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
        prompt.trim(),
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
        <textarea
          className="lecturePrompt"
          aria-label="学习主题"
          placeholder="今天想学什么？例如：用直观的例子解释贝叶斯定理…"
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
            disabled={loading || !prompt.trim()}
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
