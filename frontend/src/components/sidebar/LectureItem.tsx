import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { BookOpen, MoreHorizontal } from "lucide-react";
import { useHistoryStore } from "../../store/historyStore";
import { useLectureStore } from "../../store/lectureStore";
import { useLectureLibraryStore } from "../../store/lectureLibraryStore";
import type { LectureLibraryItem, LifecycleAction } from "../../api/lectureLibrary";
import LectureService from "../../services/lectureService";
import LibraryService from "../../services/lectureLibraryService";
import WorkspaceClient from "../../services/workspaceClient";
import { useWorkspaceStore } from "../../store/workspaceStore";
import { useOptionalNavigate } from "../../utils/safeNavigate";
import DeleteLectureDialog from "../lecture/DeleteLectureDialog";
function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleString("zh-CN", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
function sourceBadgeLabel(lecture: LectureLibraryItem): string | null {
  if (lecture.status === "draft") return "草稿";
  if (lecture.source_type !== "mcp") return null;
  const agent = (lecture.source_agent || "").trim();
  const lower = agent.toLowerCase();
  if (lower.includes("codex")) return "Codex";
  if (lower.includes("agy") || lower.includes("antigravity")) return "AGY";
  return agent ? agent.slice(0, 12) : "MCP";
}
const labels: Record<LifecycleAction, string> = { archive: "归档", unarchive: "取消归档", trash: "删除", restore: "恢复" };
export default function LectureItem({ lecture, collapsed, onSelect }: { lecture: LectureLibraryItem; collapsed: boolean; onSelect?: () => void }) {
  const navigate = useOptionalNavigate();
  const selected = useHistoryStore(state => state.currentLectureId);
  const badge = sourceBadgeLabel(lecture);
  const pending = useLectureLibraryStore(state => state.pending[lecture.id]);
  const error = useLectureLibraryStore(state => state.errors[lecture.id]);
  const [menu, setMenu] = useState<{ top: number; left: number } | null>(null);
  const [dialog, setDialog] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const actions: LifecycleAction[] = lecture.lifecycle === "trashed" ? ["restore"] : [lecture.lifecycle === "archived" ? "unarchive" : "archive", "trash"];
  const focusTrigger = () => {
    if (trigger.current?.isConnected) trigger.current.focus();
    else document.querySelector<HTMLButtonElement>('[aria-label="课程分类"] button[aria-pressed="true"]')?.focus();
  };
  function closeMenu() { setMenu(null); focusTrigger(); }
  useEffect(() => {
    if (!menu) return;
    const first = popup.current?.querySelector<HTMLButtonElement>('button:not(:disabled)');
    (first || popup.current)?.focus();
    const outside = (event: PointerEvent) => {
      if (!popup.current?.contains(event.target as Node) && !trigger.current?.contains(event.target as Node)) { setMenu(null); trigger.current?.focus(); }
    };
    const reposition = () => { setMenu(null); trigger.current?.focus(); };
    document.addEventListener("pointerdown", outside);
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => { document.removeEventListener("pointerdown", outside); window.removeEventListener("resize", reposition); window.removeEventListener("scroll", reposition, true); };
  }, [menu]);
  function perform(action: LifecycleAction) {
    closeMenu();
    if (action === "trash") setDialog(true);
    else void LibraryService.mutate(useLectureLibraryStore.getState().entities[lecture.id] || lecture, action);
  }
  function select() {
    const activeDraft = useWorkspaceStore.getState().activeDraft;
    if (activeDraft && activeDraft.lectureId !== lecture.id) {
      WorkspaceClient.detachDraft();
    }
    if (selected === lecture.id && useLectureStore.getState().id !== lecture.id) void LectureService.load(lecture.id);
    else useHistoryStore.getState().selectLecture(lecture.id);
    navigate(`/lecture/${lecture.id}`);
    onSelect?.();
  }
  return (
    <div className={`lectureLibraryRow${selected === lecture.id ? " activeLibraryRow" : ""}`}>
      {lecture.lifecycle === "trashed" ? <div className="lectureTrashItem" title={lecture.title}>
        {collapsed ? <BookOpen size={17} /> : <><span className="sidebarItemTitle">{lecture.title}{badge && <span className={`lectureSourceBadge${lecture.status === "draft" ? " isDraft" : ""}`}>{badge}</span>}</span><span className="sidebarItemTime">原分类：{lecture.archived_at ? "已归档" : "学习记录"} · {formatDate(lecture.deleted_at!)}</span></>}
      </div> : <button type="button" className="sidebarItem lectureHistoryItem lectureSelect" aria-pressed={selected === lecture.id} title={lecture.title} onClick={select}>
        {collapsed ? <BookOpen size={18} /> : <><span className="sidebarItemTitle">{lecture.title}{badge && <span className={`lectureSourceBadge${lecture.status === "draft" ? " isDraft" : ""}`}>{badge}</span>}</span><time className="sidebarItemTime" dateTime={lecture.created_at}>{formatDate(lecture.created_at)}</time></>}
      </button>}
      <button ref={trigger} type="button" className="iconButton lectureMore" aria-label={`更多操作 ${lecture.title}`} aria-haspopup="menu" aria-expanded={Boolean(menu)} disabled={pending}
        title={lecture.blocked_reason || "更多操作"} onClick={() => {
          if (menu) { closeMenu(); return; }
          const rect = trigger.current!.getBoundingClientRect();
          setMenu({ top: Math.max(8, Math.min(rect.bottom + 4, window.innerHeight - 155)), left: Math.max(8, Math.min(rect.right - 176, window.innerWidth - 184)) });
        }}><MoreHorizontal size={18} /></button>
      {!collapsed && pending && <span className="libraryRowStatus" role="status">正在更新…</span>}
      {!collapsed && lecture.blocked_reason && <span className="libraryRowStatus">{lecture.blocked_reason}</span>}
      {error && <div className="libraryRowError" role="alert">{error.message}<button className="textButton" disabled={pending} onClick={() => perform(error.action)}>重试</button></div>}
      {menu && createPortal(<div ref={popup} className="lectureActionMenu" role="menu" tabIndex={-1} aria-label={`${lecture.title} 操作`} style={menu}
        onKeyDown={event => {
          if (event.key === "Escape" || event.key === "Tab") { if (event.key === "Escape") event.preventDefault(); closeMenu(); }
          if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
            event.preventDefault(); const buttons = Array.from(popup.current!.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'));
            if (!buttons.length) return;
            const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
            const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1 : (index + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length;
            buttons[next].focus();
          }
        }}>
        {actions.map(action => <button key={action} type="button" role="menuitem" className={action === "trash" ? "dangerAction" : ""} disabled={!lecture.allowed_actions.includes(action)} onClick={() => perform(action)}>{labels[action]}</button>)}
        {lecture.blocked_reason && <p>{lecture.blocked_reason}</p>}
      </div>, document.body)}
      {dialog && <DeleteLectureDialog lecture={lecture} close={() => { setDialog(false); focusTrigger(); }} confirm={() => {
        setDialog(false); focusTrigger(); void LibraryService.mutate(useLectureLibraryStore.getState().entities[lecture.id] || lecture, "trash");
      }} />}
    </div>
  );
}
