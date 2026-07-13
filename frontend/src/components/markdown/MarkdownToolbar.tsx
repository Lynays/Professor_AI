import { useLectureStore } from "../../store/lectureStore";

export default function MarkdownToolbar() {

    const title = useLectureStore(

        (state) => state.title

    );

    return (

        <div className="markdownToolbar">

            <div className="toolbarTitle">

                {title || "Lecture"}

            </div>

            <div className="toolbarRight">

                Markdown

            </div>

        </div>

    );

}