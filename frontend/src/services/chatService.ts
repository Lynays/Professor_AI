import { askQuestion } from "../api/chat";
import { useChatStore } from "../store/chatStore";
import { useLectureStore } from "../store/lectureStore";
import { usePDFStore } from "../store/pdfStore";
class ChatService {
  async ask(question: string) {
    const lecture = useLectureStore.getState();
    if (!lecture.id || lecture.detailLoading || lecture.status !== "completed")
      throw new Error("请先加载已完成的课程");
    const chat = useChatStore.getState();
    const epoch = chat.epoch;
    const res = await askQuestion({
      lecture_id: lecture.id,
      section_id: usePDFStore.getState().selectedSectionId,
      question,
    });
    if (
      useLectureStore.getState().id === lecture.id &&
      useChatStore.getState().epoch === epoch
    ) {
      chat.addMessage({ role: "user", content: question });
      chat.addMessage({ role: "assistant", content: res.answer });
    }
  }
}
export default new ChatService();
