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
  return (
    <Tag
      id={sectionId ? `section-${sectionId}` : undefined}
      className={`markdownHeading heading${level}${sectionId && selected === sectionId ? " activeHeading" : ""}`}
    >
      {section ? (
        <button
          className="headingButton"
          aria-pressed={selected === section.id}
          title="选择此章节作为问答范围"
          onClick={() => {
            const chat = useChatStore.getState();
            if (!chat.pending && selected !== section.id) chat.setRetry(null);
            setSection(section.id, section.title);
          }}
        >
          {children}
        </button>
      ) : (
        children
      )}
    </Tag>
  );
}
