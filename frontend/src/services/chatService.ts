import { askQuestion } from "../api/chat";

import { useChatStore } from "../store/chatStore";
import { useLectureStore } from "../store/lectureStore";
import { usePDFStore } from "../store/pdfStore";

class ChatService {

    async ask(

        question: string

    ) {

        const lecture = useLectureStore.getState();

        const pdf = usePDFStore.getState();

        const chat = useChatStore.getState();

        chat.addMessage({

            role: "user",

            content: question

        });

        try{
            const res = await askQuestion({

                lecture_id: lecture.id,

                section_id: pdf.selectedSection,

                question

            });

            chat.addMessage({

                role: "assistant",

                content: res.answer

            });
        }
        catch(error){

            console.error(error);

            chat.addMessage({

                role:"assistant",

                content:

                "⚠️ Sorry, something went wrong. Please check your backend connection."

            });
        console.log({
            lecture: lecture.id,
            section: pdf.selectedSection
        });


        }

    }

}

export default new ChatService();