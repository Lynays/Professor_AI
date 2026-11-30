import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";

interface Props {
  children: string;
  inline?: boolean;
  className?: string;
}

export default function InlineMarkdown({
  children,
  inline = false,
  className,
}: Props) {
  if (!children) return null;
  if (inline) {
    return (
      <span className={className ? `interactiveInlineMd ${className}` : "interactiveInlineMd"}>
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkMath]}
          rehypePlugins={[rehypeKatex]}
          components={{
            p: ({ children: content }) => <>{content}</>,
          }}
        >
          {children}
        </ReactMarkdown>
      </span>
    );
  }
  return (
    <div className={className ? `interactiveBlockMd ${className}` : "interactiveBlockMd"}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex]}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
