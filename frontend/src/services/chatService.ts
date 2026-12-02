import { askQuestion, type AskRequest } from "../api/chat";
import { messagesFor, useChatStore } from "../store/chatStore";
import { useLectureStore } from "../store/lectureStore";
import { usePDFStore } from "../store/pdfStore";
import LectureService from "./lectureService";

function requestId() {
  // getRandomValues also works on ordinary classroom HTTP origins.
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
}

export function chatErrorDetail(error: unknown): { code?: string; message?: string } {
  const detail = (error as {response?: {data?: {detail?: unknown}}})?.response?.data?.detail;
  if (!detail || typeof detail !== "object") return {};
  return {
    code: "code" in detail && typeof detail.code === "string" ? detail.code : undefined,
    message: "message" in detail && typeof detail.message === "string" ? detail.message : undefined,
  };
}

class ChatService {
  async ask(question: string) {
    const lecture = useLectureStore.getState();
    if (!lecture.id || lecture.detailLoading || lecture.status !== "completed")
      throw new Error("请先加载已完成的课程");
    const chat = useChatStore.getState();
    const reference = chat.pending;
    const request: AskRequest = chat.retry?.question === question ? chat.retry : {
      lecture_id: lecture.id,
      section_id: reference ? reference.sectionId : usePDFStore.getState().selectedSectionId,
      ...(reference && {visual_context: structuredClone(reference.context)}),
      question, request_id: requestId(),
    };
    chat.setRetry(request);
    const current = () => useLectureStore.getState().id === lecture.id && useChatStore.getState().epoch === chat.epoch;
    while (current()) {
      try {
        const answer = await askQuestion(request);
        if (!current()) return;
        const messages = messagesFor({...answer, question}, reference?.summary);
        useChatStore.setState(state => ({
          messages: answer.chat_id && state.messages.some(m => m.chatId === answer.chat_id)
            ? state.messages : [...state.messages, ...messages],
          pending: state.pending === reference ? null : state.pending,
          retry: state.retry === request ? null : state.retry,
        }));
        return;
      } catch (error) {
        if (!current()) return;
        const {code} = chatErrorDetail(error);
        if (code === "request_processing") {
          await new Promise(resolve => setTimeout(resolve, 1000));
          continue;
        }
        if (code === "request_id_conflict" && useChatStore.getState().retry === request) chat.setRetry(null);
        if ((error as { response?: { status?: number } })?.response?.status === 404)
          await LectureService.verifyAccess(lecture.id);
        throw error;
      }
    }
  }
}
export default new ChatService();
