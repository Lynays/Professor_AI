import Sidebar from "../components/sidebar/Sidebar";

import LectureInput from "../components/lecture/LectureInput";

import MarkdownViewer from "../components/markdown/MarkdownViewer";

import PDFViewer from "../components/pdf/PDFViewer";

import ChatWindow from "../components/chat/ChatWindow";

import ChatInput from "../components/chat/ChatInput";

import { usePDFStore } from "../store/pdfStore";

import LectureProgress from "../components/lecture/LectureProgress";

export default function LecturePage(){


    const showPDF = usePDFStore(

        state=>state.showPDF

    );

    return(

        <div className="lecturePage">

            <aside className="leftSidebar">

                <Sidebar/>

            </aside>

            <main className="centerPanel">

                <LectureInput/>

                <LectureProgress />

                <div className="viewerArea">

                    {

                        showPDF

                        &&

                        <PDFViewer/>

                    }

                    <MarkdownViewer/>

                </div>

            </main>

            <aside className="rightSidebar">

                <ChatWindow/>


            </aside>

        </div>

    );

}