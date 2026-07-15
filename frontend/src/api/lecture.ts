import api from "./axios";

export interface StartLectureRequest {

    prompt: string;

    pdf?: File;

    api_key: string;

    model: string;

    local: boolean;

}

export interface StartLectureResponse {
    task_id: string;
}

// 和后端 progress_store 推送的事件格式一一对应
export type LectureProgressEvent =
    | { type: "init"; steps: string[] }
    | { type: "step"; index: number; total: number; label: string }
    | { type: "result"; data: any }
    | { type: "error"; message: string };

export async function startLecture(

    req: StartLectureRequest

): Promise<StartLectureResponse> {

    const form = new FormData();

    form.append("prompt", req.prompt);
    form.append("api_key", req.api_key);
    form.append("model", req.model);
    form.append("local", String(req.local));

    if (req.pdf) {
        form.append("pdf", req.pdf);
    }

    const res = await api.post(

        "/lecture",

        form,

        {

            headers: {

                "Content-Type":

                    "multipart/form-data"

            }

        }

    );

    return res.data;

}

/**
 * 订阅某个 task_id 的生成进度（SSE）。
 * 返回一个 close() 函数，用于在组件卸载或任务结束时手动关闭连接。
 *
 * 用法：
 *   const close = subscribeLectureProgress(taskId, {
 *     onInit: (steps) => ...,
 *     onStep: (evt) => ...,
 *     onResult: (data) => ...,
 *     onError: (msg) => ...,
 *   });
 */
export function subscribeLectureProgress(
    taskId: string,
    handlers: {
        onInit?: (steps: string[]) => void;
        onStep?: (evt: { index: number; total: number; label: string }) => void;
        onResult?: (data: any) => void;
        onError?: (message: string) => void;
    }
): () => void {

    // axios 实例里配置的 baseURL 拿不到，这里假设和 REST 请求同源同前缀。
    // 如果你的 axios baseURL 不是 "/api"，把下面这行换成实际的后端地址前缀。
    const base = api.defaults.baseURL ?? "/api";

    const source = new EventSource(`${base}/lecture/stream/${taskId}`);

    source.onmessage = (event) => {

        let payload: LectureProgressEvent;

        try {
            payload = JSON.parse(event.data);
        } catch {
            return;
        }

        switch (payload.type) {

            case "init":
                handlers.onInit?.(payload.steps);
                break;

            case "step":
                handlers.onStep?.(payload);
                break;

            case "result":
                handlers.onResult?.(payload.data);
                source.close();
                break;

            case "error":
                handlers.onError?.(payload.message);
                source.close();
                break;
        }
    };

    source.onerror = () => {
        // 连接异常断开（比如后端重启、网络问题）
        handlers.onError?.("连接中断，请重试");
        source.close();
    };

    return () => source.close();
}

export interface LectureDetail {
    id: number;
    title: string;
    markdown: string;
    pdf_path: string | null;
    created_at: string;
    chats: { question: string; answer: string }[];
}

export async function fetchLectureDetail(id: number): Promise<LectureDetail> {
    const res = await api.get(`/lecture/${id}`);
    return res.data;
}