import { useNavigate, Link } from "react-router-dom";
import { useState, useEffect, useRef } from "react";
import {
  Cloud,
  Monitor,
  ArrowRight,
  Sparkles,
  LoaderCircle,
  BookOpen,
} from "lucide-react";
import { useSettingsStore } from "../store/settingsStore";
import type { Settings } from "../store/settingsStore";
import SettingsService from "../services/settingsService";
import { errorMessage } from "../api/axios";
import ThemeSwitcher from "../components/ui/ThemeSwitcher";
import { useAppearanceStore } from "../store/appearanceStore";
export default function Home() {
  const navigate = useNavigate();
  const scholar = useAppearanceStore((state) => state.theme === "scholar");
  const settings = useSettingsStore((state) => state.settings);
  const update = useSettingsStore((state) => state.update);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const dirty = useRef(false);
  const lock = useRef(false);
  const names = useRef({
    cloud: settings.local ? "" : settings.model,
    local: settings.local ? settings.model : "",
  });
  useEffect(() => {
    let active = true;
    SettingsService.load()
      .then((data) => {
        if (active && !dirty.current && data) {
          update(data);
          names.current[data.local ? "local" : "cloud"] = data.model;
        }
      })
      .catch((error) => {
        if (active) setError(errorMessage(error));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [update]);
  function edit(values: Partial<Settings>) {
    dirty.current = true;
    setError("");
    update(values);
  }
  function switchMode(local: boolean) {
    if (local === settings.local) return;
    names.current[settings.local ? "local" : "cloud"] = settings.model;
    edit({ local, model: names.current[local ? "local" : "cloud"] });
  }
  async function save() {
    if (lock.current) return;
    if (!settings.model.trim()) {
      setError("请输入模型名称。");
      return;
    }
    if (!settings.local && !settings.apiKey.trim()) {
      setError("请输入 OpenRouter API Key。");
      return;
    }
    lock.current = true;
    setSaving(true);
    setError("");
    try {
      await SettingsService.save({ ...settings, model: settings.model.trim() });
      navigate("/lecture");
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      lock.current = false;
      setSaving(false);
    }
  }
  return (
    <main className="homeContainer">
      <section className="homeCard">
        <div className="homeAppearance">
          <span>选择你的学习氛围</span>
          <ThemeSwitcher />
        </div>
        <div className="brandMark">
          {scholar ? <BookOpen size={26} /> : <Sparkles size={26} />}
        </div>
        <span className="eyebrow">{scholar ? "THE READING ROOM" : "PERSONALIZED LEARNING"}</span>
        <h1>Professor AI</h1>
        <p className="homeIntro">
          {scholar ? "读有所思，学有所获。" : "让每一次学习，都有适合你的讲解。"}
          <br />
          {scholar ? "为你的好奇心，留一间安静的书斋。" : "配置模型，开启你的专属课堂。"}
        </p>
        <div className="modeSwitch" role="group" aria-label="模型运行模式">
          <button
            aria-pressed={!settings.local}
            disabled={saving}
            onClick={() => switchMode(false)}
          >
            <Cloud size={17} />
            云端模型
          </button>
          <button
            aria-pressed={settings.local}
            disabled={saving}
            onClick={() => switchMode(true)}
          >
            <Monitor size={17} />
            本地 Ollama
          </button>
        </div>
        <fieldset disabled={saving} className="fieldStack">
          {!settings.local && (
            <label htmlFor="apiKey">
              OpenRouter API Key
              <input
                id="apiKey"
                type="password"
                autoComplete="off"
                placeholder="输入你的 API Key"
                value={settings.apiKey}
                onChange={(e) => edit({ apiKey: e.target.value })}
              />
            </label>
          )}
          <label htmlFor="modelName">
            {settings.local ? "Ollama 模型名称" : "OpenRouter 模型名称"}
            <input
              id="modelName"
              list={settings.local ? undefined : "cloudModels"}
              placeholder={
                settings.local
                  ? "例如 llama3.2:latest"
                  : "例如 provider/model（支持自定义）"
              }
              value={settings.model}
              onChange={(e) => edit({ model: e.target.value })}
            />
          </label>
          <datalist id="cloudModels">
            <option value="openai/gpt-5.5" />
            <option value="anthropic/claude-sonnet-4" />
            <option value="google/gemini-2.5-pro" />
            <option value="deepseek/deepseek-r1" />
          </datalist>
          <p className="fieldHint">
            {settings.local
              ? "请先启动本机 Ollama，并填写已安装的模型名称。"
              : "填写 OpenRouter 上可用的模型 ID，或从输入建议中选择。"}
          </p>
        </fieldset>
        {loading && (
          <p className="inlineStatus" role="status">
            <LoaderCircle size={15} className="spin" />
            正在读取已保存的设置…
          </p>
        )}
        {error && (
          <p className="notice error" role="alert">
            {error}
          </p>
        )}
        <button
          className="primaryButton"
          disabled={saving || loading || !settings.model.trim()}
          onClick={() => void save()}
        >
          {saving ? (
            <LoaderCircle className="spin" size={18} />
          ) : (
            <ArrowRight size={18} />
          )}
          {saving ? "正在保存…" : "保存并进入课堂"}
        </button>
        <Link className="quietLink" to="/lecture">
          返回已有课程
        </Link>
      </section>
    </main>
  );
}
