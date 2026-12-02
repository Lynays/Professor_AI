import { create } from "zustand";
import type { Section } from "../api/lecture";

interface LectureStore {
  id: number;
  title: string;
  markdown: string;
  sections: Section[];
  detailLoading: boolean;
  detailError: string | null;
  reviewWarning: string | null;
  status: string;
  setLecture: (
    id: number,
    title: string,
    markdown: string,
    sections?: Section[],
    status?: string,
    reviewWarning?: string | null,
  ) => void;
  setDetailLoading: (loading: boolean) => void;
  setDetailError: (message: string | null) => void;
  clear: () => void;
}
export const useLectureStore = create<LectureStore>((set) => ({
  id: 0,
  title: "",
  markdown: "",
  sections: [],
  detailLoading: false,
  detailError: null,
  reviewWarning: null,
  status: "",
  setLecture: (id, title, markdown, sections = [], status = "completed", reviewWarning = null) =>
    set({ id, title, markdown, sections, status, reviewWarning }),
  setDetailLoading: (detailLoading) => set({ detailLoading }),
  setDetailError: (detailError) => set({ detailError }),
  clear: () =>
    set({
      id: 0,
      title: "",
      markdown: "",
      sections: [],
      detailLoading: false,
      detailError: null,
      reviewWarning: null,
      status: "",
    }),
}));
