import { startLecture } from "../api/lecture";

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

        console.log({

            apiKey,

            model,

            local

        });

        const lectureStore = useLectureStore.getState();

        const pdfStore = usePDFStore.getState();

        const chatStore = useChatStore.getState();

        const historyStore = useHistoryStore.getState();

        lectureStore.setLoading(true);

        try {

            const result = await startLecture({

                prompt,

                pdf,

                api_key: apiKey,

                model,

                local

            });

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

                pdfStore.setPDF(

                    result.pdf_path

                );
                historyStore.addPDF({

                    id: result.pdf_id,

                    filename: result.pdf_name,

                    path: result.pdf_path

                });
            }

            chatStore.clear();

        }

        finally {

            lectureStore.setLoading(false);

        }

    }

}

export default new LectureService();