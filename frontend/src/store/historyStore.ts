import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
export interface LectureHistory {
  id: number;
  title: string;
  createdAt: string;
}
export interface PDFHistory {
  id: number;
  filename: string;
  path: string;
}
interface HistoryStore {
  lectures: LectureHistory[];
  pdfs: PDFHistory[];
  currentLectureId?: number;
  currentPDFId?: number;
  setLectures: (items: LectureHistory[]) => void;
  addLecture: (item: LectureHistory) => void;
  removeLecture: (id: number) => void;
  selectLecture: (id: number) => void;
  clearSelection: () => void;
  setPDFs: (items: PDFHistory[]) => void;
  addPDF: (item: PDFHistory) => void;
  removePDF: (id: number) => void;
  selectPDF: (id: number) => void;
  clear: () => void;
}
function merge<T extends { id: number }>(items: T[], existing: T[]): T[] {
  return [
    ...items,
    ...existing.filter((item) => !items.some((next) => next.id === item.id)),
  ];
}
export const useHistoryStore = create<HistoryStore>()(
  persist(
    (set) => ({
      lectures: [],
      pdfs: [],
      setLectures: (lectures) => set({ lectures: merge(lectures, []) }),
      addLecture: (item) =>
        set((state) => ({ lectures: merge([item], state.lectures) })),
      removeLecture: (id) =>
        set((state) => ({
          lectures: state.lectures.filter((item) => item.id !== id),
        })),
      selectLecture: (currentLectureId) => set({ currentLectureId }),
      clearSelection: () => set({ currentLectureId: undefined, currentPDFId: undefined }),
      setPDFs: (pdfs) => set({ pdfs: merge(pdfs, []) }),
      addPDF: (item) => set((state) => ({ pdfs: merge([item], state.pdfs) })),
      removePDF: (id) =>
        set((state) => ({ pdfs: state.pdfs.filter((item) => item.id !== id) })),
      selectPDF: (currentPDFId) => set({ currentPDFId }),
      clear: () =>
        set({
          lectures: [],
          pdfs: [],
          currentLectureId: undefined,
          currentPDFId: undefined,
        }),
    }),
    {
      name: "professorai-selection",
      storage: createJSONStorage(() => sessionStorage),
      partialize: (state) => ({ currentLectureId: state.currentLectureId }),
    },
  ),
);
