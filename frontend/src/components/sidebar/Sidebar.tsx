import { useEffect, useState } from "react";
import {
  FileText,
  PanelLeftClose,
  PanelLeftOpen,
  Sparkles,
  RefreshCw,
  Plus,
} from "lucide-react";
import LectureItem from "./LectureItem";
import { useHistoryStore } from "../../store/historyStore";
import { useLectureStore } from "../../store/lectureStore";
import { usePDFStore } from "../../store/pdfStore";
import { useLectureLibraryStore } from "../../store/lectureLibraryStore";
import LibraryService from "../../services/lectureLibraryService";
import type { LibraryView } from "../../api/lectureLibrary";
import LectureService from "../../services/lectureService";
import WorkspaceClient from "../../services/workspaceClient";
import { useComposerStore } from "../../store/composerStore";
import { useOptionalNavigate } from "../../utils/safeNavigate";
export default function Sidebar() {
  const navigate = useOptionalNavigate();
  const [collapsed, setCollapsed] = useState(false);
  const view = useLectureLibraryStore(state => state.view);
  const page = useLectureLibraryStore(state => state.pages[state.view]);
  const counts = useLectureLibraryStore(state => state.counts);
  const notice = useLectureLibraryStore(state => state.notice);
  const pdfs = useHistoryStore(state => state.pdfs);
  useEffect(() => { void LibraryService.refresh(view); }, [view]);
  useEffect(() => { void LibraryService.refreshPDFs(); }, []);
  function selectPDF(id: number) {
    if (useHistoryStore.getState().currentLectureId === id) {
      if (
        useLectureStore.getState().id === id &&
        usePDFStore.getState().currentPDF
      )
        usePDFStore.getState().open();
      else void LectureService.load(id);
    } else useHistoryStore.getState().selectLecture(id);
  }
  return (
    <aside
      className={`leftSidebar${collapsed ? " collapsed" : ""}`}
      aria-label="课程与教材历史"
    >
      <header className="sidebarHeader">
        {!collapsed && (
          <div className="sidebarLogo">
            <span className="sidebarLogoIcon">
              <Sparkles size={20} />
            </span>
            <span className="sidebarLogoText">Professor AI</span>
          </div>
        )}
        <button
          className="iconButton"
          aria-label={collapsed ? "展开历史" : "收起历史"}
          aria-expanded={!collapsed}
          onClick={() => setCollapsed(!collapsed)}
        >
          {collapsed ? (
            <PanelLeftOpen size={19} />
          ) : (
            <PanelLeftClose size={19} />
          )}
        </button>
      </header>
      <button
        type="button"
        className="newSessionButton"
        aria-label="新建会话"
        title="新建会话"
        onClick={() => {
          WorkspaceClient.detachDraft();
          LectureService.newSession();
          useComposerStore.getState().resetForNewSession();
          useLectureLibraryStore.getState().setView("active");
          navigate("/lecture");
          requestAnimationFrame(() => document.querySelector<HTMLTextAreaElement>(".lecturePrompt")?.focus());
        }}
      >
        <Plus size={18} aria-hidden="true" />
        {!collapsed && <span>新建会话</span>}
      </button>
      {!collapsed && page.loading && (
        <p className="sidebarEmpty" role="status">
          正在读取历史…
        </p>
      )}
      {!collapsed && page.error && (
        <p className="notice error" role="alert">
          {page.error}
          <button
            className="textButton"
            disabled={page.loading}
            onClick={() => {
              void LibraryService.refresh(view);
              void LibraryService.refreshPDFs();
            }}
          >
            <RefreshCw size={13} />
            重试
          </button>
        </p>
      )}
      <div className="sidebarBody">
        <section className="sidebarSection">
          <div className="libraryViews" aria-label="课程分类">
            {(["active", "archived", "trash"] as LibraryView[]).map(category => (
              <button key={category} type="button" aria-label={{ active: "学习记录", archived: "已归档", trash: "回收站" }[category]} aria-pressed={view === category} title={{ active: "学习记录", archived: "已归档", trash: "回收站" }[category]} onClick={() => useLectureLibraryStore.getState().setView(category)}>
                {collapsed ? { active: "学", archived: "档", trash: "收" }[category] : <>{ { active: "学习记录", archived: "已归档", trash: "回收站" }[category]} <span>{counts[category]}</span></>}
              </button>
            ))}
          </div>
          {!collapsed && view === "trash" && <p className="libraryTrashNote">课程可恢复，文件仍保留；本操作不会释放磁盘空间。</p>}
          {!collapsed && notice && <p className="libraryNotice" role="status">{notice}</p>}
          {!collapsed && !page.loading && !page.items.length && <p className="sidebarEmpty">{{ active: "你的课程会保存在这里", archived: "暂无已归档课程", trash: "回收站为空" }[view]}</p>}
          {page.items.map(lecture => <LectureItem key={lecture.id} lecture={lecture} collapsed={collapsed} />)}
          {page.cursor && <button className="textButton libraryLoadMore" disabled={page.loading} onClick={() => void LibraryService.loadMore(view)} aria-label="加载更多课程">{collapsed ? "更多" : "加载更多"}</button>}
        </section>
        <section className="sidebarSection">
          {!collapsed && (
            <h2 className="sidebarSectionHeading">
              <FileText size={15} />
              我的教材<span>{pdfs.length}</span>
            </h2>
          )}
          {!collapsed && !page.loading && !pdfs.length && (
            <p className="sidebarEmpty">添加 PDF，让课堂更贴近教材</p>
          )}
          {pdfs.map((pdf) => (
            <button
              className="sidebarItem pdfHistoryItem"
              key={pdf.id}
              title={pdf.filename}
              aria-label={`打开教材 ${pdf.filename}`}
              onClick={() => selectPDF(pdf.id)}
            >
              <FileText size={16} />
              {!collapsed && <span>{pdf.filename}</span>}
            </button>
          ))}
        </section>
      </div>
      {!collapsed && (
        <footer className="sidebarFooter">
          <span className="statusDot" />
          为你的好奇心，留一间课堂
        </footer>
      )}
    </aside>
  );
}
