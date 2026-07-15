import { useEffect, useState } from "react";

import LectureItem from "./LectureItem";
import PDFItem from "./PDFItem";

import { useHistoryStore } from "../../store/historyStore";
import { fetchLectureHistory, fetchPDFHistory } from "../../api/history";

export default function Sidebar() {

    const [collapsed, setCollapsed] = useState(false);

    const lectures = useHistoryStore(
        state => state.lectures
    );

    const pdfs = useHistoryStore(
        state => state.pdfs
    );

    const setLectures = useHistoryStore(
        state => state.setLectures
    );

    const setPDFs = useHistoryStore(
        state => state.setPDFs
    );

    useEffect(() => {

        async function loadHistory() {

            try {

                const [lectureData, pdfData] = await Promise.all([
                    fetchLectureHistory(),
                    fetchPDFHistory(),
                ]);

                setLectures(lectureData);
                setPDFs(pdfData);

            } catch (err) {

                console.error("Failed to load history:", err);

            }

        }

        loadHistory();

    }, []);

    return (

        <div
            className={
                collapsed
                    ? "leftSidebar collapsed"
                    : "leftSidebar"
            }
        >

            <div className="sidebarHeader">

                <button
                    className={
                        collapsed
                            ? "collapseButton collapsed"
                            : "collapseButton"
                    }
                    onClick={() => setCollapsed(!collapsed)}
                    aria-label="Toggle sidebar"
                    type="button"
                >
                    <span></span>
                    <span></span>
                    <span></span>
                </button>

                {

                    !collapsed &&

                    <div className="sidebarLogo">

                        <div className="sidebarLogoIcon">
                            P
                        </div>

                        <div className="sidebarLogoText">
                            Professor AI
                        </div>

                    </div>

                }

            </div>

            <div className="sidebarBody">

                <PDFItem

                    files={pdfs.map(pdf => pdf.filename)}
                    collapsed={collapsed}

                />

                <div className="sidebarSection">

                    {

                        !collapsed &&

                        <div className="sidebarTitleWrap">

                            <div className="sidebarTitleLine"></div>

                            <div className="sidebarTitle">

                                Lecture History

                            </div>

                            <div className="sidebarTitleLine"></div>

                        </div>

                    }

                    {

                        lectures.length === 0

                            ?

                            (

                                !collapsed &&

                                <div className="sidebarEmpty">

                                    No Lecture

                                </div>

                            )

                            :

                            lectures.map(lecture => (

                                <LectureItem

                                    key={lecture.id}
                                    lecture={lecture}
                                    collapsed={collapsed}
                                />

                            ))

                    }

                </div>

            </div>

        </div>

    );

}
