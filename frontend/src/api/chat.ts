import api from "./axios";
import type { VisualBlock, VisualContext } from "../components/interactive/visualContext";

export interface AskRequest {
  request_id?: string;
  lecture_id: number;
  section_id: number | null;
  question: string;
  visual_context?: VisualContext;
}
export type SavedVisual = { summary: string } & (
  { kind?: undefined } |
  Extract<VisualContext, {kind: "sandbox_state"}> |
  (Extract<VisualContext, {kind: "template"}> & {metrics?: {x: number; y: number; area: number}})
);
export interface ChatResult {
  answer: string;
  chat_id?: number;
  section_id?: number | null;
  visual_blocks?: VisualBlock[];
  visual_context?: SavedVisual | null;
}
export async function askQuestion(req: AskRequest): Promise<ChatResult> {
  return (await api.post("/chat", req)).data;
}
