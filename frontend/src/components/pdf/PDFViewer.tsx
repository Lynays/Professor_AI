import { useState } from "react";

import { Document, Page } from "react-pdf";

import PDFToolbar from "./PDFToolbar";

import { usePDFStore } from "../../store/pdfStore";

export default function PDFViewer(){

    const file = usePDFStore(

        state=>state.currentPDF

    );

    const page = usePDFStore(

        state=>state.currentPage

    );

    const [pages,setPages]=useState(0);

    return(

<div className="pdfContainer">

<PDFToolbar/>

<div className="pdfContent">

{

file

?

(

<Document

file={file}

onLoadSuccess={(pdf)=>{

setPages(pdf.numPages);

}}

>

<Page

pageNumber={

Math.min(

page,

pages||1

)

}

width={520}

/>

</Document>

)

:

(

<div className="pdfEmpty">

No PDF Uploaded

</div>

)

}

</div>

</div>

    )

}