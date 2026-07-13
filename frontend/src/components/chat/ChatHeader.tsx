import { usePDFStore } from "../../store/pdfStore";


export default function ChatHeader(){

    const section = usePDFStore(
        state=>state.selectedSection
    );


    return(

        <div className="chatHeader">


            <div className="chatHeaderLeft">

                <div className="chatTitle">

                    Question & Answer

                </div>


                <div className="chatSubtitle">

                    AI Lecture Assistant

                </div>


            </div>



            <div className="chatSection">

                {
                    section

                    ?

                    `Current Section : ${section}`

                    :

                    "General Question"
                }

            </div>


        </div>

    )

}