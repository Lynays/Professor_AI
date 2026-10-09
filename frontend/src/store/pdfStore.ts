import { create } from "zustand";
interface PDFStore {
    currentPDF: string; filename: string; currentPage: number; selectedSection: string;
    selectedSectionId: number | null; showPDF: boolean;
    setPDF: (path: string, filename?: string) => void;
    setPage: (page: number) => void;
    setSection: (id: number | null, title: string) => void;
    open: () => void; close: () => void;
}
export const usePDFStore = create<PDFStore>(set => ({
    currentPDF: "", filename: "", currentPage: 1, selectedSection: "", selectedSectionId: null, showPDF: false,
    setPDF: (path, filename = "") => set({ currentPDF: path, filename, currentPage: 1, selectedSection: "",
                         selectedSectionId: null, showPDF: Boolean(path) }),
    setPage: currentPage => set({ currentPage: Math.max(1, currentPage) }),
    setSection: (selectedSectionId, selectedSection) => set({ selectedSectionId, selectedSection }),
    open: () => set(state => ({ showPDF: Boolean(state.currentPDF) })),
    close: () => set({ showPDF: false }),
}));
