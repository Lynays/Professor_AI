import api from "./axios";
import type { ModelProvider, Settings } from "../store/settingsStore";

export type SettingsInput = Pick<Settings, "provider" | "model"> & { apiKey: string };

interface SettingsResponse {
  success: boolean;
  provider?: ModelProvider;
  model_name?: string;
  has_api_key?: boolean;
  use_local_model?: boolean;
}

export async function saveSettings({ provider, apiKey, model }: SettingsInput): Promise<{ success: boolean }> {
  return (await api.post("/settings", { provider, api_key: apiKey, model_name: model })).data;
}

export async function loadSettings(): Promise<Settings | null> {
  const { data } = await api.get<SettingsResponse>("/settings");
  if (!data.success) return null;
  return {
    provider: data.provider ?? (data.use_local_model ? "ollama" : "openrouter"),
    model: data.model_name ?? "",
    hasApiKey: Boolean(data.has_api_key),
  };
}
