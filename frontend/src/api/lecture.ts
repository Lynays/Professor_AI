import type { ChatResult } from "./chat";
import type { VisualBlock } from "../components/interactive/visualContext";
import api from "./axios";
import type { ModelProvider } from "../store/settingsStore";

export interface Section { id: number; title: string; level: number; order: number; start_line?: number | null }
export interface LectureDetail {
    id: number;
    title: string;
    markdown: string;
    pdf_path: string | null;
    pdf_name: string | null;
    created_at: string;
    status: string;
    error: string | null;
    review_warning?: string | null;
    source_type?: string;
    source_agent?: string | null;
    sections: Section[];
    visual_blocks?: VisualBlock[];
    chats: (ChatResult & { question: string })[];
}
export interface LectureResult {
    id: number; title: string; markdown: string; pdf_path: string | null;
    pdf_name: string | null; created_at: string;
    review_warning?: string | null;
}
export interface StartLectureRequest {
    prompt: string; pdf?: File; model: string; provider: ModelProvider;
}
export type LectureProgressEvent =
    | { type: "init"; steps: string[] }
    | { type: "step"; index: number; total: number; label: string }
    | { type: "result"; data: LectureResult }
    | { type: "error"; message: string };

export async function startLecture(req: StartLectureRequest): Promise<{ task_id: string }> {
    const form = new FormData();
    form.append("prompt", req.prompt);
    form.append("model", req.model);
    form.append("provider", req.provider);
    if (req.pdf) form.append("pdf", req.pdf);
    return (await api.post("/lecture", form)).data;
}

export function subscribeLectureProgress(taskId: string, handlers: {
    onInit: (steps: string[]) => void;
    onStep: (index: number) => void;
    onResult: (data: LectureResult) => void;
    onError: (message: string) => void;
}): () => void {
    const source = new EventSource(`${api.defaults.baseURL}/lecture/stream/${taskId}`);
    source.onmessage = event => {
        let payload: LectureProgressEvent;
        try { payload = JSON.parse(event.data); }
        catch { handlers.onError("进度数据格式无效"); source.close(); return; }
        switch (payload.type) {
            case "init": handlers.onInit(payload.steps); break;
            case "step": handlers.onStep(payload.index); break;
            case "result": source.close(); handlers.onResult(payload.data); break;
            case "error": source.close(); handlers.onError(payload.message); break;
        }
    };
    let retries = 0;
    source.onerror = () => {
        if (++retries >= 3) {
            source.close();
            handlers.onError("连接中断，请从历史课程检查结果后重试");
        }
    };
    return () => source.close();
}

export async function fetchLectureDetail(id: number, signal?: AbortSignal): Promise<LectureDetail> {
    return (await api.get(`/lecture/${id}`, { signal })).data;
}
