import { usePDFStore } from "../../store/pdfStore";

export default function PDFToolbar() {

    const currentPage = usePDFStore(

        state => state.currentPage

    );

    const currentPDF = usePDFStore(

        state => state.currentPDF

    );

    return (

        <div className="pdfToolbar">

            <div>

                📄 {

                    currentPDF

                    ?

                    currentPDF.split("/").pop()

                    :

                    "No PDF"

                }

            </div>

            <div>

                Page {currentPage}

            </div>

        </div>

    )

}