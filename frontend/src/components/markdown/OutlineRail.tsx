import { MessageCircle } from "lucide-react";
import { useLectureStore } from "../../store/lectureStore";
import { usePDFStore } from "../../store/pdfStore";
import { useChatStore } from "../../store/chatStore";

interface Props {
  activeSectionId: number | null;
  progressPct: number;
  hidden: boolean;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onFocusAsk: () => void;
}

export default function OutlineRail({
  activeSectionId,
  progressPct,
  hidden,
  mobileOpen,
  onCloseMobile,
  onFocusAsk,
}: Props) {
  const sections = useLectureStore((state) => state.sections);
  const selectedSectionId = usePDFStore((state) => state.selectedSectionId);
  const setSection = usePDFStore((state) => state.setSection);

  if (!sections.length) return null;

  const outlineItems = sections.filter((s) => s.level <= 3);
  const items = outlineItems.length ? outlineItems : sections;

  function jumpTo(id: number) {
    const el = document.getElementById(`section-${id}`);
    el?.scrollIntoView({ behavior: "smooth", block: "start" });
    onCloseMobile();
  }

  function focusSection(id: number, title: string) {
    const chat = useChatStore.getState();
    if (!chat.pending && selectedSectionId !== id) chat.setRetry(null);
    setSection(id, title);
    onFocusAsk();
    onCloseMobile();
  }

  return (
    <nav
      className={`tocRail${hidden ? " isHidden" : ""}${mobileOpen ? " isMobileOpen" : ""}`}
      aria-label="本课章节目录"
    >
      <div className="tocHeader">
        <span>本课大纲</span>
        <span className="tabular">{progressPct}%</span>
      </div>
      {items.map((section) => {
        const isActive = activeSectionId === section.id;
        const isScoped = selectedSectionId === section.id;
        return (
          <div
            key={section.id}
            className={`tocItem${isActive ? " isActive" : ""}${isScoped ? " isScoped" : ""}`}
          >
            <button
              type="button"
              className={`tocJumpBtn level${Math.min(4, Math.max(1, section.level))}`}
              title={section.title}
              onClick={() => jumpTo(section.id)}
            >
              {section.title}
            </button>
            <button
              type="button"
              className="tocAskBtn"
              aria-label={`聚焦章节 ${section.title} 提问`}
              title="聚焦此章节提问"
              onClick={() => focusSection(section.id, section.title)}
            >
              <MessageCircle size={13} />
            </button>
          </div>
        );
      })}
    </nav>
  );
}
