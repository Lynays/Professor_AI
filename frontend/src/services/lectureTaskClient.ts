import api from "../api/axios";
import type { LectureProgressEvent, LectureResult } from "../api/lecture";

export interface LectureTaskStatusResponse {
  task_id: string;
  lecture_id: number | null;
  status: "queued" | "running" | "completed" | "failed";
  error: string | null;
  review_warning?: string | null;
}

export async function fetchLectureTask(taskId: string): Promise<LectureTaskStatusResponse> {
  return (await api.get(`/lecture/tasks/${encodeURIComponent(taskId)}`)).data;
}

export function subscribeLectureProgress(taskId: string, handlers: {
  onConnected: () => void;
  onInit: (steps: string[]) => void;
  onStep: (index: number) => void;
  onResult: (data: LectureResult) => void;
  onError: (message: string) => void;
  onDisconnect: () => void;
}): () => void {
  let source: EventSource | undefined;
  let retryTimer: ReturnType<typeof setTimeout> | undefined;
  let retries = 0;
  let closed = false;

  const close = () => {
    if (closed) return;
    closed = true;
    if (retryTimer) clearTimeout(retryTimer);
    source?.close();
  };

  const connect = () => {
    if (closed) return;
    source = new EventSource(`${api.defaults.baseURL}/lecture/stream/${encodeURIComponent(taskId)}`);
    source.onopen = () => {
      retries = 0;
      handlers.onConnected();
    };
    source.onmessage = event => {
      let payload: LectureProgressEvent;
      try {
        payload = JSON.parse(event.data);
      } catch {
        close();
        handlers.onError("进度数据格式无效");
        return;
      }
      retries = 0;
      switch (payload.type) {
        case "init": handlers.onInit(payload.steps); break;
        case "step": handlers.onStep(payload.index); break;
        case "result": close(); handlers.onResult(payload.data); break;
        case "error": close(); handlers.onError(payload.message); break;
      }
    };
    source.onerror = () => {
      source?.close();
      source = undefined;
      retries += 1;
      if (retries >= 3) {
        close();
        handlers.onDisconnect();
        return;
      }
      const base = Math.min(1000 * 2 ** (retries - 1), 15000);
      retryTimer = setTimeout(() => {
        retryTimer = undefined;
        connect();
      }, base + Math.floor(Math.random() * Math.min(250, base / 4)));
    };
  };

  connect();
  return close;
}
