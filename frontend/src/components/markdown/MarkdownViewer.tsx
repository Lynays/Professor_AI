import { useCallback, useRef } from "react";
import { VisualManifest } from "../interactive/visualContext";
import { BookOpen, LoaderCircle } from "lucide-react";
import ReactMarkdown from "react-markdown";
import type { Components } from "react-markdown";
import type { Root, RootContent, Element } from "hast";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import MarkdownSection from "./MarkdownSection";
import { createInteractiveMarkdownComponents } from "../interactive/markdownComponents";
import { useLectureStore } from "../../store/lectureStore";

const heading =
  (level: 1 | 2 | 3 | 4 | 5 | 6): Components["h1"] =>
  ({ node, children, ...props }) => {
    if (!node?.position) {
      const Tag = `h${level}` as const;
      return <Tag {...props}>{children}</Tag>;
    }
    const value = (node as Element | undefined)?.properties["data-section-id"];
    return (
      <MarkdownSection level={level} sectionId={typeof value === "number" ? value : undefined}>
        {children}
      </MarkdownSection>
    );
  };

const components = createInteractiveMarkdownComponents({
  h1: heading(1),
  h2: heading(2),
  h3: heading(3),
  h4: heading(4),
  h5: heading(5),
  h6: heading(6),
});

export default function MarkdownViewer({
  onScrollMetrics,
}: {
  onScrollMetrics?: (progressPct: number, activeSectionId: number | null) => void;
} = {}) {
  const loading = useLectureStore((state) => state.detailLoading);
  const status = useLectureStore((state) => state.status);
  const reviewWarning = useLectureStore((state) => state.reviewWarning);
  const markdown = useLectureStore((state) => state.markdown);
  const blocks = useLectureStore((state) => state.visualBlocks);
  const id = useLectureStore((state) => state.id);
  const sections = useLectureStore((state) => state.sections);
  const scrollRef = useRef<HTMLDivElement>(null);

  const handleScroll = useCallback(() => {
    if (!onScrollMetrics || !scrollRef.current) return;
    const container = scrollRef.current;
    const max = Math.max(1, container.scrollHeight - container.clientHeight);
    const pct = Math.min(100, Math.round((container.scrollTop / max) * 100));

    let activeId: number | null = sections.length ? sections[0].id : null;
    const containerTop = container.getBoundingClientRect().top;
    for (const sec of sections) {
      const el = document.getElementById(`section-${sec.id}`);
      if (el && el.getBoundingClientRect().top - containerTop <= 130) {
        activeId = sec.id;
      }
    }
    onScrollMetrics(pct, activeId);
  }, [onScrollMetrics, sections]);

  // Older servers omitted start_line. A present null is an explicitly unresolved heading.
  const assignSectionIds = () => (tree: Root) => {
    const positioned = sections.some((section) => "start_line" in section);
    const byLine = new Map(sections.map((section) => [section.start_line, section]));
    let index = 0;
    function visit(node: Root | RootContent) {
      if (node.type === "element" && /^h[1-6]$/.test(node.tagName)) {
        const section =
          node.position &&
          (positioned ? byLine.get(node.position.start.line) : sections[index++]);
        if (section) node.properties["data-section-id"] = section.id;
      }
      if ("children" in node) node.children.forEach(visit);
    }
    visit(tree);
  };

  return (
    <div className="markdownContainer">
      {reviewWarning && (
        <p className="notice reviewWarning" role="status">
          {reviewWarning}
        </p>
      )}
      <div className="markdownContent" ref={scrollRef} onScroll={handleScroll}>
        <div className="markdownBody">
          {loading ? (
            <div className="emptyState">
              <LoaderCircle className="spin" size={28} />
              <h2>正在打开课程…</h2>
            </div>
          ) : !markdown ? (
            <div className="emptyState">
              <span className="emptyIcon">
                <BookOpen size={24} />
              </span>
              <span className="eyebrow">LECTURE STUDIO</span>
              <h2>
                {status === "failed"
                  ? "这节课程生成失败"
                  : status === "draft"
                    ? "外部大脑正在编写课程"
                    : status === "generating"
                      ? "这节课程还在生成"
                      : "探索，理解，掌握"}
              </h2>
              <p>
                {status === "draft" ? (
                  "外部大脑正在编写课程，首个单元完成后将自动显示"
                ) : (
                  <>
                    在下方输入想学习的主题，或添加 PDF 教材，
                    <br />
                    为你生成结构清晰、含公式与交互实验的深度讲义。
                  </>
                )}
              </p>
              <div className="emptySteps">
                <span>01 提出学习主题</span>
                <span>02 阅读与旁注思考</span>
                <span>03 随堂问答与练习</span>
              </div>
            </div>
          ) : (
            <VisualManifest.Provider value={blocks}>
              <ReactMarkdown
                key={id}
                remarkPlugins={[remarkGfm, remarkMath]}
                rehypePlugins={[assignSectionIds, rehypeKatex]}
                components={components}
              >
                {markdown || "# 欢迎\n\n请开始一节课程。"}
              </ReactMarkdown>
            </VisualManifest.Provider>
          )}
        </div>
      </div>
    </div>
  );
}
