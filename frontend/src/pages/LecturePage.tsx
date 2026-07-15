import { useEffect, useState } from "react";

import Sidebar from "../components/sidebar/Sidebar";
import LectureInput from "../components/lecture/LectureInput";
import MarkdownViewer from "../components/markdown/MarkdownViewer";
import PDFViewer from "../components/pdf/PDFViewer";
import ChatWindow from "../components/chat/ChatWindow";
import LectureProgress from "../components/lecture/LectureProgress";

import { usePDFStore } from "../store/pdfStore";
import { useHistoryStore } from "../store/historyStore";
import { useLectureStore } from "../store/lectureStore";

import { fetchLectureDetail } from "../api/lecture";

export default function LecturePage() {

    const showPDF = usePDFStore(
        state => state.showPDF
    );

    const currentLectureId = useHistoryStore(
        state => state.currentLectureId
    );

    const setLecture = useLectureStore(
        state => state.setLecture
    );

    const [chatCollapsed, setChatCollapsed] = useState(false);

    useEffect(() => {

        if (currentLectureId === undefined) {
            return;
        }

        const loadLecture = async () => {

            try {

                const detail = await fetchLectureDetail(currentLectureId);

                setLecture(
                    detail.id,
                    detail.title,
                    detail.markdown
                );

            } catch (err) {

                console.error("Failed to load lecture:", err);

            }

        };

        loadLecture();

    }, [currentLectureId, setLecture]);

    return (

        <div className="lecturePage">

            <Sidebar />

            <main className="centerPanel">

                <LectureInput />

                <LectureProgress />

                <div className="viewerArea">

                    {
                        showPDF &&
                        <PDFViewer />
                    }

                    <MarkdownViewer />

                </div>

            </main>

            <aside
                className={
                    chatCollapsed
                        ? "rightSidebar collapsed"
                        : "rightSidebar"
                }
            >

                <ChatWindow
                    collapsed={chatCollapsed}
                    setCollapsed={setChatCollapsed}
                />

            </aside>

        </div>

    );

}