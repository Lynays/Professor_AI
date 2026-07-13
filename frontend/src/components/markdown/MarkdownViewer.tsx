import ReactMarkdown from "react-markdown";

import remarkGfm from "remark-gfm";

import remarkMath from "remark-math";

import rehypeKatex from "rehype-katex";

import "katex/dist/katex.min.css";

import MarkdownToolbar from "./MarkdownToolbar";

import MarkdownSection from "./MarkdownSection";

import { useLectureStore } from "../../store/lectureStore";

export default function MarkdownViewer() {

    const markdown = useLectureStore(

        (state) => state.markdown

    );

    return (

        <div className="markdownContainer">

            <MarkdownToolbar />

            <div className="markdownContent">

                <ReactMarkdown

                    remarkPlugins={[

                        remarkGfm,

                        remarkMath

                    ]}

                    rehypePlugins={[

                        rehypeKatex

                    ]}

                    components={{

                        h1({ children }) {

                            return (

                                <MarkdownSection

                                    level={1}

                                >

                                    {children}

                                </MarkdownSection>

                            );

                        },

                        h2({ children }) {

                            return (

                                <MarkdownSection

                                    level={2}

                                >

                                    {children}

                                </MarkdownSection>

                            );

                        },

                        h3({ children }) {

                            return (

                                <MarkdownSection

                                    level={3}

                                >

                                    {children}

                                </MarkdownSection>

                            );

                        }

                    }}

                >

                    {

                        markdown ||

                        "# Welcome\n\nPlease start a lecture."

                    }

                </ReactMarkdown>

            </div>

        </div>

    );

}