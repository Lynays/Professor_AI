import { create } from "zustand";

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

    setLectures: (lectures: LectureHistory[]) => void;

    addLecture: (lecture: LectureHistory) => void;

    removeLecture: (id: number) => void;

    selectLecture: (id: number) => void;

    setPDFs: (pdfs: PDFHistory[]) => void;

    addPDF: (pdf: PDFHistory) => void;

    removePDF: (id: number) => void;

    selectPDF: (id: number) => void;

    clear: () => void;

}

export const useHistoryStore = create<HistoryStore>((set) => ({

    lectures: [],

    pdfs: [],

    currentLectureId: undefined,

    currentPDFId: undefined,

    setLectures: (lectures) =>

        set({

            lectures

        }),

    addLecture: (lecture) =>

        set((state) => ({

            lectures: [

                lecture,

                ...state.lectures

            ]

        })),

    removeLecture: (id) =>

        set((state) => ({

            lectures: state.lectures.filter(

                lecture => lecture.id !== id

            )

        })),

    selectLecture: (id) =>

        set({

            currentLectureId: id

        }),

    setPDFs: (pdfs) =>

        set({

            pdfs

        }),

    addPDF: (pdf) =>

        set((state) => ({

            pdfs: [

                pdf,

                ...state.pdfs

            ]

        })),

    removePDF: (id) =>

        set((state) => ({

            pdfs: state.pdfs.filter(

                pdf => pdf.id !== id

            )

        })),

    selectPDF: (id) =>

        set({

            currentPDFId: id

        }),

    clear: () =>

        set({

            lectures: [],

            pdfs: [],

            currentLectureId: undefined,

            currentPDFId: undefined

        })

}));