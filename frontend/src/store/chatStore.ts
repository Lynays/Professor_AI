import { create } from "zustand";

export interface ChatMessage {

    role:

        | "user"

        | "assistant";

    content: string;

}

interface ChatStore {

    messages: ChatMessage[];

    addMessage: (

        msg: ChatMessage

    ) => void;

    clear: () => void;

}

export const useChatStore = create<ChatStore>((set) => ({

    messages: [],

    addMessage: (

        msg

    ) =>

        set(

            state => ({

                messages: [

                    ...state.messages,

                    msg

                ]

            })

        ),

    clear: () =>

        set({

            messages: []

        })

}));