import { ChevronLeft, ChevronRight, MessageCircle } from "lucide-react";
export default function ChatHeader({
  collapsed,
  toggle,
}: {
  collapsed: boolean;
  toggle: () => void;
}) {
  return (
    <header className="chatHeader">
      <div className="chatHeaderLeft">
        {!collapsed && (
          <>
            <span className="smallIcon">
              <MessageCircle size={20} />
            </span>
            <div>
              <h2 className="chatTitle">随堂问答</h2>
              <p className="chatSubtitle">把不懂的地方，聊明白</p>
            </div>
          </>
        )}
        <button
          className="iconButton"
          onClick={toggle}
          aria-label={collapsed ? "展开问答" : "收起问答"}
          aria-expanded={!collapsed}
        >
          {collapsed ? <ChevronLeft size={18} /> : <ChevronRight size={18} />}
        </button>
      </div>
    </header>
  );
}
