import { usePDFStore } from "../../store/pdfStore";

export default function PDFToolbar() {

    const currentPage = usePDFStore(
        state => state.currentPage
    );

    const currentPDF = usePDFStore(
        state => state.currentPDF
    );

    const fileName = currentPDF
        ? currentPDF.split("/").pop()
        : null;

    return (

        <div className="pdfToolbar">

            <div className="pdfToolbarLeft">

                {
                    fileName
                    ?
                    <>
                        <span className="pdfIcon">
                            📄
                        </span>

                        <span
                            className="pdfFileName"
                            title={fileName}
                        >
                            {fileName}
                        </span>
                    </>
                    :
                    <>
                        <span className="pdfIcon">
                            📄
                        </span>

                        <span className="pdfEmptyText">
                            No PDF Uploaded
                        </span>
                    </>
                }

            </div>

            {

                fileName &&

                <div className="pdfPageBadge">

                    Page {currentPage}

                </div>

            }

        </div>

    );

}