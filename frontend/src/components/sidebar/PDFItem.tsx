interface PDFListProps {

    files: string[];

}

export default function PDFList({

    files

}: PDFListProps) {

    return (

        <div>

            <h3 className="sidebarTitle">

                📄 PDF

            </h3>

            <div className="sidebarList">

                {

                    files.length === 0 ?

                        (

                            <div className="emptyText">

                                No PDF

                            </div>

                        )

                        :

                        files.map(file => (

                            <div

                                className="listItem"

                                key={file}

                            >

                                {file}

                            </div>

                        ))

                }

            </div>

        </div>

    )

}