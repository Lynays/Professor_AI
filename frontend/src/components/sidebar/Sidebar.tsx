import LectureItem from "./LectureItem";

import PDFItem from "./PDFItem";

import { useHistoryStore } from "../../store/historyStore";

export default function Sidebar() {

    const lectures = useHistoryStore(

        state => state.lectures

    );

    const pdfs = useHistoryStore(

        state => state.pdfs

    );

    return (

        <div className="sidebarContainer">

            <div className="sidebarSection">

                <div className="sidebarTitle">

                    Uploaded PDFs

                </div>

                {

                    pdfs.length === 0

                        ?

                        (

                            <div className="sidebarEmpty">

                                No PDF

                            </div>

                        )

                        :

                        pdfs.map(pdf => (

                            <PDFItem

                                key={pdf.id}

                                pdf={pdf}

                            />

                        ))

                }

            </div>

            <div className="sidebarSection">

                <div className="sidebarTitle">

                    Lecture History

                </div>

                {

                    lectures.length === 0

                        ?

                        (

                            <div className="sidebarEmpty">

                                No Lecture

                            </div>

                        )

                        :

                        lectures.map(lecture => (

                            <LectureItem

                                key={lecture.id}

                                lecture={lecture}

                            />

                        ))

                }

            </div>

        </div>

    );

}