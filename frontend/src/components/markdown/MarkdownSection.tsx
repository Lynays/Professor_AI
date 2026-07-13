import { ReactNode } from "react";

import { usePDFStore } from "../../store/pdfStore";

interface Props {

    level: number;

    children: ReactNode;

}

export default function MarkdownSection({

    level,

    children

}: Props) {

    const open = usePDFStore((state) => state.open);

    const setSection = usePDFStore((state) => state.setSection);

    const text = String(children);

    const Tag = `h${level}` as keyof JSX.IntrinsicElements;

    return (

        <Tag

            className="markdownHeading"

            onClick={() => {

                setSection(text);

                open();

            }}

        >

            {children}

        </Tag>

    );

}