import { create } from "zustand";

interface PDFStore {

    currentPDF: string;

    currentPage: number;

    selectedSection: string;

    showPDF: boolean;

    setPDF: (

        path: string

    ) => void;

    setPage: (

        page: number

    ) => void;

    setSection: (

        section: string

    ) => void;

    open: () => void;

    close: () => void;

}

export const usePDFStore = create<PDFStore>((set) => ({

    currentPDF: "",

    currentPage: 1,

    selectedSection: "",

    showPDF: false,

    setPDF: (

        path

    ) =>

        set({

            currentPDF: path

        }),

    setPage: (

        page

    ) =>

        set({

            currentPage: page

        }),

    setSection: (

        section

    ) =>

        set({

            selectedSection: section

        }),

    open: () =>

        set({

            showPDF: true

        }),

    close: () =>

        set({

            showPDF: false

        })

}));