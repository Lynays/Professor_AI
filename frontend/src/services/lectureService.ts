import {
  fetchLectureDetail,
  startLecture,
} from "../api/lecture";
import type { LectureDetail, LectureResult } from "../api/lecture";
import { errorMessage, resourceURL } from "../api/axios";
import { fetchLectureTask, subscribeLectureProgress } from "./lectureTaskClient";
import type { LectureTaskStatusResponse } from "./lectureTaskClient";
import { useLectureStore } from "../store/lectureStore";
import { useTaskStore } from "../store/taskStore";
import { usePDFStore } from "../store/pdfStore";
import { useChatStore } from "../store/chatStore";
import { useHistoryStore } from "../store/historyStore";
import { usePracticeStore } from "../store/practiceStore";
import LibraryService from "./lectureLibraryService";

let controller: AbortController | undefined;
let revision = 0;
let generating = false;
let restoring: Promise<void> | undefined;
const taskWatchers = new Map<string, Promise<void>>();

export function applyLecture(detail: LectureDetail) {
  useLectureStore
    .getState()
    .setLecture(detail.id, detail.title, detail.markdown, detail.sections, detail.status);
  useLectureStore.getState().setDetailError(detail.error);
  usePDFStore
    .getState()
    .setPDF(detail.pdf_path ? resourceURL(detail.pdf_path) : "", detail.pdf_name || "");
  const chat = useChatStore.getState();
  chat.clear();
  detail.chats.forEach((item) => {
    chat.addMessage({ role: "user", content: item.question });
    chat.addMessage({ role: "assistant", content: item.answer });
  });
}

function refreshResultHistory() {
  void LibraryService.invalidate();
}

function statusError(error: unknown) {
  return (error as { response?: { status?: number } })?.response?.status === 404;
}

function watchTask(taskId: string, startRevision?: number, selectWhenNoLecture = false): Promise<void> {
  const watchRevision = revision;
  const existing = taskWatchers.get(taskId);
  if (existing) return existing;

  let resolveTask!: () => void;
  let rejectTask!: (error: Error) => void;
  const promise = new Promise<void>((resolve, reject) => {
    resolveTask = resolve;
    rejectTask = reject;
  });
  taskWatchers.set(taskId, promise);

  let active = true;
  let polling = false;
  let pollTimer: ReturnType<typeof setTimeout> | undefined;
  let pollAttempt = 0;
  let statusInFlight = false;
  let reconnectRequested = false;
  let stopStream = () => {};
  const cleanup = () => {
    if (!active) return;
    active = false;
    if (pollTimer) clearTimeout(pollTimer);
    stopStream();
    window.removeEventListener("online", onOnline);
    window.removeEventListener("offline", onOffline);
    taskWatchers.delete(taskId);
  };

  const finishFailure = (message: string) => {
    if (!active) return;
    useTaskStore.getState().setStatus(taskId, "failed", { error: message });
    cleanup();
    rejectTask(new Error(message));
  };

  const finishSuccess = async (result?: LectureResult, lectureId?: number | null) => {
    if (!active) return;
    const id = result?.id ?? lectureId ?? null;
    useTaskStore.getState().setStatus(taskId, "completed", { error: null, lectureId: id });
    cleanup();
    const completionRevision = revision;
    refreshResultHistory();
    try {
      let completedResult = result;
      if (!completedResult && id !== null) {
        const detail = await fetchLectureDetail(id);
        completedResult = {
          id: detail.id, title: detail.title, markdown: detail.markdown,
          pdf_path: detail.pdf_path, pdf_name: detail.pdf_name, created_at: detail.created_at,
        };
      }
      if (completedResult) {
        const history = useHistoryStore.getState();
        const shouldSelect = startRevision === revision || history.currentLectureId === completedResult.id
          || (selectWhenNoLecture && watchRevision === revision && !history.currentLectureId);
        if (shouldSelect) {
          const detail = await fetchLectureDetail(completedResult.id);
          const selected = useHistoryStore.getState().currentLectureId;
          const stillCurrent = startRevision === revision || !selected || selected === completedResult.id;
          if (stillCurrent && completionRevision === revision) {
            applyLecture(detail);
            history.selectLecture(completedResult.id);
            void LibraryService.revalidate();
          }
        }
      }
      resolveTask();
    } catch {
      // The task is completed even if loading its saved course detail temporarily fails.
      resolveTask();
    }
  };

  const acceptStatus = (status: LectureTaskStatusResponse) => {
    useTaskStore.getState().setStatus(taskId, status.status, {
      error: status.error,
      lectureId: status.lecture_id,
    });
    if (status.status === "completed") {
      void finishSuccess(undefined, status.lecture_id);
      return true;
    }
    if (status.status === "failed") {
      finishFailure(status.error || "课程生成失败");
      return true;
    }
    return false;
  };

  const schedulePoll = () => {
    if (!active || pollTimer || !polling) return;
    if (typeof navigator !== "undefined" && !navigator.onLine) {
      useTaskStore.getState().setConnectionState(taskId, "offline");
      return;
    }
    const base = Math.min(1000 * 2 ** pollAttempt, 15000);
    pollAttempt += 1;
    pollTimer = setTimeout(() => {
      pollTimer = undefined;
      void syncStatus(false);
    }, base + Math.floor(Math.random() * Math.min(250, base / 4)));
  };

  const connect = () => {
    if (!active || polling) return;
    if (!navigator.onLine) {
      polling = true;
      useTaskStore.getState().setConnectionState(taskId, "offline");
      return;
    }
    stopStream();
    useTaskStore.getState().setConnectionState(taskId, "connecting");
    stopStream = subscribeLectureProgress(taskId, {
      onConnected: () => useTaskStore.getState().setConnectionState(taskId, "connected"),
      onInit: (steps) => useTaskStore.getState().setSteps(taskId, steps),
      onStep: (index) => useTaskStore.getState().advance(taskId, index),
      onResult: (result) => void finishSuccess(result),
      onError: () => beginPolling(),
      onDisconnect: () => beginPolling(),
    });
  };

  async function syncStatus(reconnectWhenActive: boolean) {
    if (!active) return;
    reconnectRequested ||= reconnectWhenActive;
    if (statusInFlight) return;
    if (typeof navigator !== "undefined" && !navigator.onLine) {
      polling = true;
      useTaskStore.getState().setConnectionState(taskId, "offline");
      return;
    }
    useTaskStore.getState().setConnectionState(taskId, "polling");
    statusInFlight = true;
    try {
      const status = await fetchLectureTask(taskId);
      if (!active || acceptStatus(status)) return;
      if (!navigator.onLine) {
        useTaskStore.getState().setConnectionState(taskId, "offline");
        return;
      }
      if (reconnectRequested) {
        reconnectRequested = false;
        pollAttempt = 0;
        polling = false;
        connect();
      } else {
        schedulePoll();
      }
    } catch (error) {
      if (!active) return;
      if (statusError(error)) {
        finishFailure("任务记录已过期或不存在，请从课程历史打开已保存的课程。");
        return;
      }
      schedulePoll();
    } finally {
      statusInFlight = false;
    }
  }

  function beginPolling() {
    if (!active || polling) return;
    polling = true;
    stopStream();
    stopStream = () => {};
    useTaskStore.getState().setConnectionState(taskId, "polling");
    void syncStatus(false);
  }

  function onOnline() {
    if (!active || !polling) return;
    if (pollTimer) clearTimeout(pollTimer);
    pollTimer = undefined;
    pollAttempt = 0;
    void syncStatus(true);
  }

  function onOffline() {
    if (!active) return;
    beginPolling();
    useTaskStore.getState().setConnectionState(taskId, "offline");
  }

  window.addEventListener("online", onOnline);
  window.addEventListener("offline", onOffline);
  connect();
  return promise;
}

class LectureService {
  readingRevision() { return revision; }
  newSession() {
    revision++;
    controller?.abort(); controller = undefined;
    useHistoryStore.getState().clearSelection();
    useLectureStore.getState().clear();
    useChatStore.getState().clear();
    usePDFStore.getState().setPDF("");
    const tasks = useTaskStore.getState();
    if (!tasks.submitting && tasks.activeTaskIds.length === 0) tasks.dismissCurrentTask();
  }
  async verifyAccess(id: number) {
    const readRevision = revision;
    try { await fetchLectureDetail(id); return true; }
    catch (error) {
      if (statusError(error) && readRevision === revision) {
        this.clearSelection(id, "课程已移入回收站或不可用"); return false;
      }
      return true; // An unrelated resource 404 or network failure cannot delete selection.
    }
  }
  clearSelection(id: number, message: string | null = null) {
    usePracticeStore.getState().clearLecture(id);
    Object.values(useTaskStore.getState().tasksById).forEach(task => {
      if (task.lectureId === id && (task.status === "completed" || task.status === "failed")) useTaskStore.getState().clearTask(task.taskId);
    });
    const history = useHistoryStore.getState();
    history.removeLecture(id); history.removePDF(id);
    if (history.currentLectureId !== id && useLectureStore.getState().id !== id) return;
    revision++; controller?.abort(); controller = undefined;
    history.clearSelection(); useLectureStore.getState().clear();
    useLectureStore.getState().setDetailError(message);
    useChatStore.getState().clear(); usePDFStore.getState().setPDF("");
  }

  async load(id: number) {
    revision++;
    controller?.abort();
    const request = new AbortController();
    controller = request;
    // Lecture reads own only the reading state; task progress has its own store.
    useLectureStore.getState().clear();
    useLectureStore.getState().setDetailLoading(true);
    useLectureStore.getState().setDetailError(null);
    usePDFStore.getState().setPDF("");
    useChatStore.getState().clear();
    try {
      const detail = await fetchLectureDetail(id, request.signal);
      if (!request.signal.aborted) {
        applyLecture(detail);
        void LibraryService.revalidate();
      }
    } catch (error) {
      if (!request.signal.aborted) {
        if (statusError(error)) {
          this.clearSelection(id, "课程已移入回收站或不可用");
          useLectureStore.getState().setDetailError("课程已移入回收站或不可用");
        }
        else useLectureStore.getState().setDetailError(errorMessage(error));
      }
    } finally {
      if (!request.signal.aborted)
        useLectureStore.getState().setDetailLoading(false);
    }
  }

  cancelLoad() {
    controller?.abort();
    useLectureStore.getState().setDetailLoading(false);
  }

  async restoreTasks() {
    if (restoring) return restoring;
    const taskIds = [...useTaskStore.getState().activeTaskIds];
    restoring = Promise.all(taskIds.map(async (taskId) => {
      try {
        const status = await fetchLectureTask(taskId);
        useTaskStore.getState().setStatus(taskId, status.status, {
          error: status.error, lectureId: status.lecture_id,
        });
        if (status.status === "completed") {
          const readRevision = revision;
          refreshResultHistory();
          const detail = status.lecture_id ? await fetchLectureDetail(status.lecture_id) : null;
          if (detail) {
            const selected = useHistoryStore.getState().currentLectureId;
            if (readRevision === revision && (!selected || selected === detail.id)) {
              applyLecture(detail);
              useHistoryStore.getState().selectLecture(detail.id);
              void LibraryService.revalidate();
            }
          }
        } else if (status.status === "failed") {
          useTaskStore.getState().setStatus(taskId, "failed", { error: status.error || "课程生成失败" });
        } else {
          // A terminal task failure is already recorded by the watcher. It must
          // not enter the transport-error fallback and subscribe a second time.
          await watchTask(taskId, undefined, true).catch(() => {});
        }
      } catch (error) {
        if (statusError(error)) {
          useTaskStore.getState().setStatus(taskId, "failed", {
            error: "任务记录已过期或不存在，请从课程历史打开已保存的课程。",
          });
          return;
        }
        await watchTask(taskId, undefined, true).catch(() => {});
      }
    })).then(() => undefined).finally(() => { restoring = undefined; });
    return restoring;
  }

  async start(prompt: string, pdf: File | undefined, apiKey: string, model: string, local: boolean) {
    if (generating) return;
    generating = true;
    const startRevision = revision;
    controller?.abort();
    useLectureStore.getState().setDetailLoading(false);
    useTaskStore.getState().beginSubmission();
    let taskId: string | undefined;
    try {
      const response = await startLecture({ prompt, pdf, api_key: apiKey, model, local });
      taskId = response.task_id;
      // Persist the opaque task ID before opening the event stream.
      useTaskStore.getState().endSubmission();
      useTaskStore.getState().startTask(taskId);
      await watchTask(taskId, startRevision);
    } catch (error) {
      if (!taskId) useTaskStore.getState().endSubmission(errorMessage(error));
      throw error;
    } finally {
      generating = false;
    }
  }
}
export default new LectureService();
