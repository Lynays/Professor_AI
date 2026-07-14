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
        state => state.markdown
    );

    return (

        <div className="markdownContainer">

            <MarkdownToolbar />

            <div className="markdownContent">

                <div className="markdownBody">

                    <ReactMarkdown

                        remarkPlugins={[
                            remarkGfm,
                            remarkMath
                        ]}

                        rehypePlugins={[
                            rehypeKatex
                        ]}

                        components={{

                            h1(props) {

                                return (
                                    <MarkdownSection level={1}>
                                        {props.children}
                                    </MarkdownSection>
                                );

                            },

                            h2(props) {

                                return (
                                    <MarkdownSection level={2}>
                                        {props.children}
                                    </MarkdownSection>
                                );

                            },

                            h3(props) {

                                return (
                                    <MarkdownSection level={3}>
                                        {props.children}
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

        </div>

    );

}