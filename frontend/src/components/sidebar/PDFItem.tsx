interface PDFListProps {

    files: string[];

    collapsed: boolean;

}

export default function PDFList({

    files,

    collapsed

}: PDFListProps) {

    return (

        <div className="sidebarSection">

            {

                !collapsed &&

                <div className="sidebarTitleWrap">

                    <div className="sidebarTitleLine"></div>

                    <div className="sidebarTitle">

                        Uploaded PDFs

                    </div>

                    <div className="sidebarTitleLine"></div>

                </div>

            }

            <div className="sidebarList">

                {

                    files.length===0

                    ?

                    (

                        !collapsed &&

                        <div className="sidebarEmpty">

                            No PDF

                        </div>

                    )

                    :

                    files.map(file=>(

                        <div

                            className="sidebarItem"

                            key={file}

                            title={file}

                        >

                            <div className="sidebarIcon">

                                📄

                            </div>

                            {

                                !collapsed &&

                                <div className="sidebarItemContent">

                                    <div className="sidebarItemTitle">

                                        {file}

                                    </div>

                                    <div className="sidebarItemSubtitle">

                                        PDF Document

                                    </div>

                                </div>

                            }

                        </div>

                    ))

                }

            </div>

        </div>

    );

}