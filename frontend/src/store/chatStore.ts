import type { AskRequest, ChatResult, SavedVisual } from "../api/chat";
import type { VisualBlock, Reference } from "../components/interactive/visualContext";
import { create } from "zustand";
export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  chatId?: number;
  blocks?: VisualBlock[];
  summary?: string;
  snapshot?: SavedVisual;
}
export function messagesFor(item: ChatResult & {question: string}, fallback?: string): ChatMessage[] {
  return [
    {role: "user", content: item.question, chatId: item.chat_id, snapshot: item.visual_context ?? undefined,
      summary: item.visual_context?.summary ?? fallback},
    {role: "assistant", content: item.answer, chatId: item.chat_id,
      blocks: item.visual_blocks?.filter(b => b.source.kind === "assistant" && b.source.chat_id === item.chat_id)},
  ];
}

interface ChatStore {
  retry: AskRequest | null;
  setRetry: (request: AskRequest | null) => void;
  messages: ChatMessage[];
  epoch: number;
  pending: Reference | null;
  setPending: (pending: Reference | null) => void;
  addMessage: (message: ChatMessage) => void;
  clear: () => void;
}
export const useChatStore = create<ChatStore>((set) => ({
  messages: [],
  epoch: 0,
  pending: null,
  retry: null,
  setRetry: retry => set({retry}),
  setPending: pending => set({pending, retry: null}),
  addMessage: (message) =>
    set((state) => ({ messages: [...state.messages, message] })),
  clear: () => set((state) => ({ messages: [], pending: null, retry: null, epoch: state.epoch + 1 })),
}));
