import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { createInteractiveMarkdownComponents } from "../interactive/markdownComponents";

import "katex/dist/katex.min.css";


interface Props {

    role: "user" | "assistant";

    content: string;

}


export default function ChatBubble({

    role,

    content

}: Props) {


    const isAssistant = role === "assistant";


    return (

        <div

            className={

                isAssistant

                ?

                "messageRow aiRow"

                :

                "messageRow userRow"

            }

        >

            <div

                className={

                    isAssistant

                    ?

                    "bubble aiBubble"

                    :

                    "bubble userBubble"

                }

            >

                <ReactMarkdown
                    remarkPlugins={[
                        remarkGfm,
                        remarkMath
                    ]}
                    rehypePlugins={[
                        rehypeKatex
                    ]}
                    components={
                        isAssistant
                            ? createInteractiveMarkdownComponents()
                            : undefined
                    }
                >

                    {content}

                </ReactMarkdown>


            </div>

        </div>

    )

}