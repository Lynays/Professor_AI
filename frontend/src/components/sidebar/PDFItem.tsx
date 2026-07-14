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

                <div className="sidebarTitle">

                    Uploaded PDFs

                </div>

            }

            <div className="sidebarList">

                {

                    files.length === 0

                    ?

                    (

                        !collapsed &&

                        <div className="emptyText">

                            No PDF

                        </div>

                    )

                    :

                    files.map(file => (

                        <div

                            className="sidebarItem"

                            key={file}

                            title={file}

                        >

                            {

                                collapsed

                                ?

                                <div className="sidebarIcon">

                                    📄

                                </div>

                                :

                                <>

                                    <div className="sidebarItemTitle">

                                        {file}

                                    </div>

                                </>

                            }

                        </div>

                    ))

                }

            </div>

        </div>

    );

}