import { create } from "zustand";

interface LectureStore {

    id: number;

    title: string;

    markdown: string;

    loading: boolean;

    setLecture: (

        id: number,

        title: string,

        markdown: string

    ) => void;

    setLoading: (

        loading: boolean

    ) => void;

    clear: () => void;

}

export const useLectureStore = create<LectureStore>((set) => ({

    id: 0,

    title: "",

    markdown: "",

    loading: false,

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

    clear: () =>

        set({

            id: 0,

            title: "",

            markdown: ""

        })

}));