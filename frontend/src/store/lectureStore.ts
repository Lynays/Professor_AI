import { create } from "zustand";

export interface ProgressState {
    steps: string[];       // 完整步骤文案列表，比如 ["正在理解你的学习需求", ...]
    completedCount: number; // 已完成的步骤数，用来判断哪些是 done / active / pending
    error: string | null;
}

interface LectureStore {

    id: number;

    title: string;

    markdown: string;

    loading: boolean;

    progress: ProgressState;

    setLecture: (

        id: number,

        title: string,

        markdown: string

    ) => void;

    setLoading: (

        loading: boolean

    ) => void;

    setProgressSteps: (steps: string[]) => void;

    advanceProgress: () => void;

    setProgressError: (message: string) => void;

    resetProgress: () => void;

    clear: () => void;

}

const initialProgress: ProgressState = {
    steps: [],
    completedCount: 0,
    error: null,
};

export const useLectureStore = create<LectureStore>((set) => ({

    id: 0,

    title: "",

    markdown: "",

    loading: false,

    progress: initialProgress,

    setLecture: (

        id,

        title,

        markdown

    ) =>

        set({

            id,

            title,

            markdown

        }),

    setLoading: (

        loading

    ) =>

        set({

            loading

        }),

    setProgressSteps: (steps) =>
        set((state) => ({
            progress: { ...state.progress, steps, completedCount: 0, error: null }
        })),

    advanceProgress: () =>
        set((state) => ({
            progress: {
                ...state.progress,
                completedCount: Math.min(
                    state.progress.completedCount + 1,
                    state.progress.steps.length
                )
            }
        })),

    setProgressError: (message) =>
        set((state) => ({
            progress: { ...state.progress, error: message }
        })),

    resetProgress: () =>
        set({ progress: initialProgress }),

    clear: () =>

        set({

            id: 0,

            title: "",

            markdown: "",

            progress: initialProgress

        })

}));
