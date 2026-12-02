import { create } from "zustand";
import type { LectureLibraryItem, LibraryView, LifecycleAction } from "../api/lectureLibrary";
export interface LibraryPage {
  items: LectureLibraryItem[];
  cursor: string | null;
  loading: boolean;
  error: string;
  version: number;
  valid: boolean;
}
const emptyPage = (): LibraryPage => ({ items: [], cursor: null, loading: false, error: "", version: 0, valid: false });
const initial = () => ({ view: "active" as LibraryView, pages: { active: emptyPage(), archived: emptyPage(), trash: emptyPage() }, counts: { active: 0, archived: 0, trash: 0 }, entities: {} as Record<number, LectureLibraryItem>, pending: {} as Record<number, boolean>, errors: {} as Record<number, { message: string; action: LifecycleAction }>, notice: "" });
interface LibraryStore extends ReturnType<typeof initial> {
  setView: (view: LibraryView) => void;
  invalidate: () => void;
  reset: () => void;
}
export const useLectureLibraryStore = create<LibraryStore>((set) => ({
  ...initial(),
  setView: (view) => set({ view }),
  invalidate: () => set(state => ({ pages: Object.fromEntries(Object.entries(state.pages).map(([view, page]) => [view, { ...page, version: page.version + 1, valid: false, loading: false }])) as Record<LibraryView, LibraryPage> })),
  reset: () => set(state => {
    const next = initial();
    for (const view of ["active", "archived", "trash"] as const) next.pages[view].version = state.pages[view].version + 1;
    return next;
  }),
}));
