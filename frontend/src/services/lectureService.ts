import { startLecture, subscribeLectureProgress } from "../api/lecture";

import { useLectureStore } from "../store/lectureStore";
import { usePDFStore } from "../store/pdfStore";
import { useChatStore } from "../store/chatStore";
import { useHistoryStore } from "../store/historyStore";

class LectureService {

    async start(

        prompt: string,

        pdf: File | undefined,

        apiKey: string,

        model: string,

        local: boolean

    ) {

        const lectureStore = useLectureStore.getState();
        const pdfStore = usePDFStore.getState();
        const chatStore = useChatStore.getState();
        const historyStore = useHistoryStore.getState();

        lectureStore.setLoading(true);
        lectureStore.resetProgress();

        try {

            // 第一步：提交任务，立刻拿到 task_id（这一步很快，不会等 Crew 跑完）
            const { task_id } = await startLecture({

                prompt,

                pdf,

                api_key: apiKey,

                model,

                local

            });

            // 第二步：订阅 SSE 进度流，等真正的结果或错误
            await new Promise<void>((resolve, reject) => {

                subscribeLectureProgress(task_id, {

                    onInit: (steps) => {
                        lectureStore.setProgressSteps(steps);
                    },

                    onStep: () => {
                        lectureStore.advanceProgress();
                    },

                    onResult: (result) => {

                        lectureStore.setLecture(
                            result.id,
                            result.title,
                            result.markdown
                        );

                        historyStore.addLecture({
                            id: result.id,
                            title: result.title,
                            createdAt: result.created_at
                        });

                        if (result.pdf_path) {

                            pdfStore.setPDF(result.pdf_path);

                            historyStore.addPDF({
                                id: result.pdf_id,
                                filename: result.pdf_name,
                                path: result.pdf_path
                            });
                        }

                        chatStore.clear();

                        resolve();
                    },

                    onError: (message) => {
                        lectureStore.setProgressError(message);
                        reject(new Error(message));
                    },

                });

            });

        }
        finally {

            lectureStore.setLoading(false);

        }

    }

}

export default new LectureService();
