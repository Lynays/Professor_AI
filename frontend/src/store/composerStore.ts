import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

interface ComposerStore {
  mode: "template" | "custom";
  templateId: string;
  topic: string;
  customPrompt: string;
  draftRevision: number;
  sessionRevision: number;
  setMode: (mode: "template" | "custom") => void;
  setTemplateId: (templateId: string) => void;
  setTopic: (topic: string) => void;
  setCustomPrompt: (prompt: string) => void;
  clearDraft: (mode: "template" | "custom") => void;
  resetForNewSession: () => void;
}

export const useComposerStore = create<ComposerStore>()(
  persist(
    (set) => ({
      mode: "template",
      templateId: "universal-teaching",
      topic: "",
      customPrompt: "",
      draftRevision: 0,
      sessionRevision: 0,
      setMode: (mode) => set((state) => ({ mode, draftRevision: state.draftRevision + 1 })),
      setTemplateId: (templateId) => set((state) => ({ templateId, draftRevision: state.draftRevision + 1 })),
      setTopic: (topic) => set((state) => ({ topic, draftRevision: state.draftRevision + 1 })),
      setCustomPrompt: (customPrompt) => set((state) => ({ customPrompt, draftRevision: state.draftRevision + 1 })),
      clearDraft: (mode) => set((state) => mode === "template"
        ? { topic: "", draftRevision: state.draftRevision + 1 }
        : { customPrompt: "", draftRevision: state.draftRevision + 1 }),
      resetForNewSession: () => set((state) => ({
        topic: "", customPrompt: "",
        draftRevision: state.draftRevision + 1,
        sessionRevision: state.sessionRevision + 1,
      })),
    }),
    {
      name: "professorai-composer",
      storage: createJSONStorage(() => sessionStorage),
      partialize: (state) => ({
        mode: state.mode, templateId: state.templateId, topic: state.topic,
        customPrompt: state.customPrompt, draftRevision: state.draftRevision,
      }),
    },
  ),
);
