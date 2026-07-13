import { useHistoryStore } from "../../store/historyStore";

interface Props {

    lecture: {

        id: number;

        title: string;

        createdAt: string;

    };

}

export default function LectureItem({

    lecture

}: Props) {

    const selectLecture = useHistoryStore(

        state => state.selectLecture

    );

    const currentLectureId = useHistoryStore(

        state => state.currentLectureId

    );

    return (

        <div

            className={

                currentLectureId === lecture.id

                    ? "sidebarItem activeSidebarItem"

                    : "sidebarItem"

            }

            onClick={() => {

                selectLecture(

                    lecture.id

                );

            }}

        >

            <div className="sidebarItemTitle">

                {lecture.title}

            </div>

            <div className="sidebarItemTime">

                {lecture.createdAt}

            </div>

        </div>

    );

}