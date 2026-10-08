import {
  fetchLectureDetail,
  startLecture,
  subscribeLectureProgress,
} from "../api/lecture";
import type { LectureDetail } from "../api/lecture";
import { errorMessage, resourceURL } from "../api/axios";
import { useLectureStore } from "../store/lectureStore";
import { usePDFStore } from "../store/pdfStore";
import { useChatStore } from "../store/chatStore";
import { useHistoryStore } from "../store/historyStore";

let controller: AbortController | undefined;
let revision = 0;
let generating = false;
export function applyLecture(detail: LectureDetail) {
  useLectureStore
    .getState()
    .setLecture(
      detail.id,
      detail.title,
      detail.markdown,
      detail.sections,
      detail.status,
    );
  usePDFStore
    .getState()
    .setPDF(
      detail.pdf_path ? resourceURL(detail.pdf_path) : "",
      detail.pdf_name || "",
    );
  const chat = useChatStore.getState();
  chat.clear();
  detail.chats.forEach((item) => {
    chat.addMessage({ role: "user", content: item.question });
    chat.addMessage({ role: "assistant", content: item.answer });
  });
  if (detail.error) useLectureStore.getState().setProgressError(detail.error);
}

class LectureService {
  async load(id: number) {
    revision++;
    controller?.abort();
    const request = new AbortController();
    controller = request;
    // Clear before loading so responses/questions cannot use the previous lesson.
    const wasGenerating = useLectureStore.getState().loading;
    useLectureStore.getState().clear();
    useLectureStore.getState().setLoading(wasGenerating);
    useLectureStore.getState().setDetailLoading(true);
    usePDFStore.getState().setPDF("");
    useChatStore.getState().clear();
    try {
      const detail = await fetchLectureDetail(id, request.signal);
      if (!request.signal.aborted) applyLecture(detail);
    } catch (error) {
      if (!request.signal.aborted)
        useLectureStore.getState().setProgressError(errorMessage(error));
    } finally {
      if (!request.signal.aborted)
        useLectureStore.getState().setDetailLoading(false);
    }
  }
  cancelLoad() {
    controller?.abort();
    useLectureStore.getState().setDetailLoading(false);
  }

  async start(
    prompt: string,
    pdf: File | undefined,
    apiKey: string,
    model: string,
    local: boolean,
  ) {
    const store = useLectureStore.getState();
    if (generating) return;
    generating = true;
    const startRevision = revision;
    controller?.abort();
    store.setDetailLoading(false);
    store.setLoading(true);
    store.resetProgress();
    try {
      const { task_id } = await startLecture({
        prompt,
        pdf,
        api_key: apiKey,
        model,
        local,
      });
      const result = await new Promise<import("../api/lecture").LectureResult>(
        (resolve, reject) => {
          subscribeLectureProgress(task_id, {
            onInit: store.setProgressSteps,
            onStep: store.advanceProgress,
            onResult: resolve,
            onError: (message) => reject(new Error(message)),
          });
        },
      );
      // A user who switched lessons during generation keeps their selected lesson.
      const history = useHistoryStore.getState();
      history.addLecture({
        id: result.id,
        title: result.title,
        createdAt: result.created_at,
      });
      if (result.pdf_path)
        history.addPDF({
          id: result.id,
          filename: result.pdf_name || "教材.pdf",
          path: result.pdf_path,
        });
      if (startRevision === revision) {
        const detail = await fetchLectureDetail(result.id);
        if (startRevision === revision) {
          applyLecture(detail);
          history.selectLecture(result.id);
        }
      }
    } catch (error) {
      store.setProgressError(errorMessage(error));
      throw error;
    } finally {
      generating = false;
      store.setLoading(false);
    }
  }
}
export default new LectureService();
