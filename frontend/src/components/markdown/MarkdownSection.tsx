import { ReactNode } from "react";
import { usePDFStore } from "../../store/pdfStore";

interface Props {
    level: number;
    children: ReactNode;
}

function getText(node: ReactNode): string {

    if (typeof node === "string") return node;

    if (typeof node === "number") return String(node);

    if (Array.isArray(node)) {

        return node.map(getText).join("");

    }

    return "";

}

export default function MarkdownSection({

    level,
    children

}: Props) {

    const open = usePDFStore(state => state.open);

    const setSection = usePDFStore(state => state.setSection);

    const selected = usePDFStore(state => state.selectedSection);

    const text = getText(children);

    const Tag = `h${level}` as keyof JSX.IntrinsicElements;

    return (

        <Tag

            id={text}

            className={

                selected === text

                    ? `markdownHeading heading${level} activeHeading`

                    : `markdownHeading heading${level}`

            }

            onClick={() => {

                setSection(text);

                open();

            }}

        >

            {children}

        </Tag>

    );

}