import { useState } from "react";

import Sidebar from "../components/sidebar/Sidebar";

import LectureInput from "../components/lecture/LectureInput";

import MarkdownViewer from "../components/markdown/MarkdownViewer";

import PDFViewer from "../components/pdf/PDFViewer";

import ChatWindow from "../components/chat/ChatWindow";

import { usePDFStore } from "../store/pdfStore";

import LectureProgress from "../components/lecture/LectureProgress";


export default function LecturePage(){


    const showPDF = usePDFStore(

        state=>state.showPDF

    );


    const [chatCollapsed,setChatCollapsed] = useState(false);



    return(

        <div className="lecturePage">


            <Sidebar/>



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




            <aside

                className={

                    chatCollapsed

                    ?

                    "rightSidebar collapsed"

                    :

                    "rightSidebar"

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