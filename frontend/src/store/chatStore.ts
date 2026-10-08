import { create } from "zustand";
export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}
interface ChatStore {
  messages: ChatMessage[];
  epoch: number;
  addMessage: (message: ChatMessage) => void;
  clear: () => void;
}
export const useChatStore = create<ChatStore>((set) => ({
  messages: [],
  epoch: 0,
  addMessage: (message) =>
    set((state) => ({ messages: [...state.messages, message] })),
  clear: () => set((state) => ({ messages: [], epoch: state.epoch + 1 })),
}));
