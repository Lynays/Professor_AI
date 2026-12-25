import { useChatStore } from "../../store/chatStore";
import type { ReactNode } from "react";
import { usePDFStore } from "../../store/pdfStore";
import { useLectureStore } from "../../store/lectureStore";

interface Props {
  level: number;
  sectionId?: number;
  children: ReactNode;
}

export default function MarkdownSection({ level, sectionId, children }: Props) {
  const setSection = usePDFStore((state) => state.setSection);
  const selected = usePDFStore((state) => state.selectedSectionId);
  const section = useLectureStore((state) =>
    state.sections.find((item) => item.id === sectionId),
  );
  const Tag = `h${level}` as "h1" | "h2" | "h3" | "h4" | "h5" | "h6";
  const isActive = Boolean(sectionId && selected === sectionId);

  return (
    <Tag
      id={sectionId ? `section-${sectionId}` : undefined}
      className={`markdownHeading heading${level}${isActive ? " activeHeading" : ""}`}
    >
      {section ? (
        <span className="headingButton">
          <button
            type="button"
            className="headingButtonContent"
            aria-pressed={isActive}
            title="选择此章节作为问答范围"
            onClick={() => {
              const chat = useChatStore.getState();
              if (!chat.pending && selected !== section.id) chat.setRetry(null);
              setSection(section.id, section.title);
            }}
          >
            {children}
          </button>
          {level > 1 && (
            <span className="headingFocusTag" aria-hidden="true">
              {isActive ? "已聚焦" : "聚焦提问"}
            </span>
          )}
        </span>
      ) : (
        children
      )}
    </Tag>
  );
}
