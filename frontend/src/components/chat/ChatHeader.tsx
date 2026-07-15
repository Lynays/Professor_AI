import { usePDFStore } from "../../store/pdfStore";

interface Props {

    collapsed:boolean;

    toggle:()=>void;

}


export default function ChatHeader({

    collapsed,

    toggle

}:Props){

    const section = usePDFStore(
        state=>state.selectedSection
    );


    return(

        <div className="chatHeader">


            <div className="chatHeaderLeft">


                <button

                    className="chatCollapseButton"

                    onClick={toggle}

                    title={
                        collapsed
                        ?
                        "Expand QA"
                        :
                        "Collapse QA"
                    }

                >

                    {
                        collapsed
                        ?
                        "◀"
                        :
                        "▶"
                    }

                </button>



                {

                    !collapsed &&

                    <>

                    <div className="chatTitle">

                        Question & Answer

                    </div>


                    <div className="chatSubtitle">

                        AI Lecture Assistant

                    </div>

                    </>

                }


            </div>



            {

                !collapsed &&

                <div className="chatSection">

                    {

                        section

                        ?

                        `Current Section : ${section}`

                        :

                        "General Question"

                    }

                </div>

            }


        </div>

    )

}