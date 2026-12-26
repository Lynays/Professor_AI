import { ChevronLeft, ChevronRight } from "lucide-react";
import { usePDFStore } from "../../store/pdfStore";

export default function ChatHeader({
  collapsed,
  toggle,
}: {
  collapsed: boolean;
  toggle: () => void;
}) {
  const section = usePDFStore((state) => state.selectedSection);

  return (
    <header className="chatHeader">
      <div className="chatHeaderLeft">
        {!collapsed && (
          <>
            <h2 className="chatTitle">随堂问答</h2>
            <span className="microBadge isNeutral">
              {section ? "章节聚焦" : "全课范围"}
            </span>
          </>
        )}
        <button
          type="button"
          className="iconButton"
          onClick={toggle}
          aria-label={collapsed ? "展开问答" : "收起问答"}
          aria-expanded={!collapsed}
        >
          {collapsed ? <ChevronLeft size={16} /> : <ChevronRight size={16} />}
        </button>
      </div>
    </header>
  );
}
