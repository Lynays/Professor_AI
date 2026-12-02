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
import { defaultSettings, useSettingsStore } from "../store/settingsStore";
import type { ModelProvider } from "../store/settingsStore";
import SettingsService from "../services/settingsService";
import { errorMessage } from "../api/axios";
import ThemeSwitcher from "../components/ui/ThemeSwitcher";
import { useAppearanceStore } from "../store/appearanceStore";

const providers = {
  openrouter: {
    name: "OpenRouter",
    icon: Cloud,
    modelLabel: "OpenRouter 模型名称",
    keyLabel: "OpenRouter API Key",
    example: "例如 provider/model",
    hint: "填写 OpenRouter 上可用的模型 ID，或从输入建议中选择。",
  },
  gemini: {
    name: "Google AI Studio",
    icon: Sparkles,
    modelLabel: "Gemini 模型名称",
    keyLabel: "Gemini API Key",
    example: "例如 gemini-4-hydrogen",
    hint: "填写 AI Studio 中可用的 Gemini 模型 ID。",
  },
  ollama: {
    name: "本地 Ollama",
    icon: Monitor,
    modelLabel: "Ollama 模型名称",
    keyLabel: "",
    example: "例如 llama3.2:latest",
    hint: "请先启动本机 Ollama，并填写已安装的模型名称。",
  },
} satisfies Record<ModelProvider, { name: string; icon: typeof Cloud; modelLabel: string; keyLabel: string; example: string; hint: string }>;

export default function Home() {
  const navigate = useNavigate();
  const scholar = useAppearanceStore((state) => state.theme === "scholar");
  const saved = useSettingsStore((state) => state.settings);
  const update = useSettingsStore((state) => state.update);
  const [provider, setProvider] = useState(saved.provider);
  const [models, setModels] = useState<Partial<Record<ModelProvider, string>>>({ [saved.provider]: saved.model });
  const [apiKey, setApiKey] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const dirty = useRef(false);
  const lock = useRef(false);
  const model = models[provider] ?? "";
  const selected = providers[provider];
  const canReuseKey = provider === saved.provider && saved.hasApiKey;
  useEffect(() => {
    let active = true;
    SettingsService.load()
      .then((data) => {
        if (!active) return;
        const configured = data ?? defaultSettings;
        update(configured);
        if (!dirty.current) {
          setProvider(configured.provider);
          setModels({ [configured.provider]: configured.model });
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
  function edited() {
    dirty.current = true;
    setError("");
  }
  function switchProvider(next: ModelProvider) {
    if (next === provider) return;
    edited();
    setProvider(next);
    setApiKey("");
  }
  async function save() {
    if (lock.current) return;
    const modelName = model.trim();
    if (!modelName) {
      setError("请输入模型名称。");
      return;
    }
    if (selected.keyLabel && !apiKey.trim() && !canReuseKey) {
      setError(`请输入 ${selected.keyLabel}。`);
      return;
    }
    lock.current = true;
    setSaving(true);
    setError("");
    try {
      await SettingsService.save({ provider, model: modelName, apiKey: apiKey.trim() });
      update({ provider, model: modelName, hasApiKey: Boolean(selected.keyLabel) });
      setApiKey("");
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
        <div className="modeSwitch" role="group" aria-label="模型服务商">
          {(Object.keys(providers) as ModelProvider[]).map((id) => {
            const { name, icon: Icon } = providers[id];
            return (
              <button key={id} aria-pressed={provider === id} disabled={saving} onClick={() => switchProvider(id)}>
                <Icon size={17} />
                {name}
              </button>
            );
          })}
        </div>
        <fieldset disabled={saving} className="fieldStack">
          {selected.keyLabel && (
            <label htmlFor="apiKey">
              {selected.keyLabel}
              <input
                id="apiKey"
                type="password"
                autoComplete="off"
                placeholder={canReuseKey ? "已配置，留空继续使用" : "输入你的 API Key"}
                value={apiKey}
                onChange={(e) => { edited(); setApiKey(e.target.value); }}
              />
            </label>
          )}
          <label htmlFor="modelName">
            {selected.modelLabel}
            <input
              id="modelName"
              list={provider === "openrouter" ? "openRouterModels" : undefined}
              placeholder={selected.example}
              value={model}
              onChange={(e) => { edited(); setModels({ ...models, [provider]: e.target.value }); }}
            />
          </label>
          <datalist id="openRouterModels">
            <option value="openai/gpt-5.5" />
            <option value="anthropic/claude-sonnet-4" />
            <option value="google/gemini-2.5-pro" />
            <option value="deepseek/deepseek-r1" />
          </datalist>
          <p className="fieldHint">
            {selected.hint}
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
          disabled={saving || loading || !model.trim()}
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
