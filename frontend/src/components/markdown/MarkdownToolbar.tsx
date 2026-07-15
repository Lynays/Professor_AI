import { useLectureStore } from "../../store/lectureStore";


export default function MarkdownToolbar(){


    const title = useLectureStore(

        state=>state.title

    );


    return (

        <div className="markdownToolbar">


            <div className="toolbarTitleWrapper">


                <div className="toolbarTitle">

                    ✦ {title || "New Lecture"}

                </div>


                <div className="toolbarSubtitle">

                    AI Generated Lecture

                </div>


            </div>



            <div className="toolbarRight">

                Markdown

            </div>


        </div>

    );

}