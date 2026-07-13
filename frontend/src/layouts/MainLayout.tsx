import Sidebar from "../components/sidebar/Sidebar";
import PDFViewer from "../components/pdf/PDFViewer";
import MarkdownViewer from "../components/markdown/MarkdownViewer";
import ChatWindow from "../components/chat/ChatWindow";
import ChatInput from "../components/chat/ChatInput";
import LectureInput from "../components/lecture/LectureInput";
import { usePDFStore } from "../store/pdfStore";
import { useLectureStore } from "../store/lectureStore";

export default function MainLayout() {

    // ===== PDF Store =====

    const showPDF = usePDFStore((state) => state.showPDF);

    const currentPDF = usePDFStore((state) => state.currentPDF);

    const currentPage = usePDFStore((state) => state.currentPage);

    // ===== Lecture Store =====

    const markdown = useLectureStore((state) => state.markdown);

    return (

        <div className="layout">

            {/* ================= 左侧导航 ================= */}

            <aside className="sidebar">

                <Sidebar />

            </aside>

            {/* ================= 中间内容 ================= */}

            <main
                className="centerPanel"
                style={{
                    gridTemplateColumns: showPDF
                        ? "45% 55%"
                        : "0 1fr"
                }}
            >

                {/* PDF */}

                <section
                    className="pdfPanel"
                    style={{
                        display: showPDF ? "block" : "none"
                    }}
                >

                    <PDFViewer />

                </section>

                {/* Markdown */}

                <section className="markdownPanel">

                    <MarkdownViewer />

                </section>

            </main>

            {/* ================= QA ================= */}

            <aside className="chat">

                <ChatWindow />

            </aside>

            {/* ================= 底部输入 ================= */}

            <footer className="bottomInput">

                <LectureInput/>

            </footer>

        </div>

    );

}