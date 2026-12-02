import { create } from "zustand";
import { persist } from "zustand/middleware";

export type ModelProvider = "openrouter" | "gemini" | "ollama";

export interface Settings {
  provider: ModelProvider;
  model: string;
  hasApiKey: boolean;
}

export const defaultSettings: Settings = { provider: "openrouter", model: "", hasApiKey: false };

interface SettingsStore {
  settings: Settings;
  update: (settings: Settings) => void;
}

export const useSettingsStore = create<SettingsStore>()(
  persist(
    (set) => ({
      settings: defaultSettings,
      update: (settings) => set({ settings }),
    }),
    {
      name: "professorai-settings-v2",
      partialize: ({ settings: { provider, model, hasApiKey } }) => ({ settings: { provider, model, hasApiKey } }),
      merge: (persisted, current) => {
        const cached = (persisted as { settings?: Partial<Settings> & { local?: boolean } } | undefined)?.settings;
        if (!cached) return current;
        return {
          ...current,
          settings: {
            provider: cached.provider ?? (cached.local ? "ollama" : "openrouter"),
            model: cached.model ?? "",
            hasApiKey: cached.hasApiKey ?? false,
          },
        };
      },
    },
  ),
);
