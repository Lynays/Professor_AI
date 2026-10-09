import { create } from "zustand";
import type { Section } from "../api/lecture";

export interface ProgressState {
  steps: string[];
  completedCount: number;
  error: string | null;
}
interface LectureStore {
  id: number;
  title: string;
  markdown: string;
  sections: Section[];
  loading: boolean;
  detailLoading: boolean;
  status: string;
  progress: ProgressState;
  setLecture: (
    id: number,
    title: string,
    markdown: string,
    sections?: Section[],
    status?: string,
  ) => void;
  setDetailLoading: (loading: boolean) => void;
  setLoading: (loading: boolean) => void;
  setProgressSteps: (steps: string[]) => void;
  advanceProgress: (index: number) => void;
  setProgressError: (message: string) => void;
  resetProgress: () => void;
  clear: () => void;
}
const initialProgress = { steps: [], completedCount: 0, error: null };
export const useLectureStore = create<LectureStore>((set) => ({
  id: 0,
  title: "",
  markdown: "",
  sections: [],
  loading: false,
  detailLoading: false,
  status: "",
  progress: initialProgress,
  setLecture: (id, title, markdown, sections = [], status = "completed") =>
    set({ id, title, markdown, sections, status }),
  setDetailLoading: (detailLoading) => set({ detailLoading }),
  setLoading: (loading) => set({ loading }),
  setProgressSteps: (steps) =>
    set({ progress: { steps, completedCount: 0, error: null } }),
  advanceProgress: (index) =>
    set((state) => ({
      progress: {
        ...state.progress,
        completedCount: Math.min(
          Math.max(state.progress.completedCount, index + 1),
          state.progress.steps.length,
        ),
      },
    })),
  setProgressError: (error) =>
    set((state) => ({ progress: { ...state.progress, error } })),
  resetProgress: () => set({ progress: initialProgress }),
  clear: () =>
    set({
      id: 0,
      title: "",
      markdown: "",
      sections: [],
      loading: false,
      detailLoading: false,
      status: "",
      progress: initialProgress,
    }),
}));
