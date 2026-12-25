import { useEffect, useMemo, useState } from "react";
import {
  BookOpen,
  FileText,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  RefreshCw,
  Search,
  Settings,
  Target,
  UserRound,
} from "lucide-react";
import LectureItem from "./LectureItem";
import BrandEmblem from "../ui/BrandEmblem";
import ThemeSwitcher from "../ui/ThemeSwitcher";
import { useHistoryStore } from "../../store/historyStore";
import { useLectureStore } from "../../store/lectureStore";
import { usePDFStore } from "../../store/pdfStore";
import { useLectureLibraryStore } from "../../store/lectureLibraryStore";
import { useSettingsStore } from "../../store/settingsStore";
import LibraryService from "../../services/lectureLibraryService";
import type { LibraryView } from "../../api/lectureLibrary";
import LectureService from "../../services/lectureService";
import WorkspaceClient from "../../services/workspaceClient";
import { useComposerStore } from "../../store/composerStore";
import { useOptionalNavigate, useOptionalPathname } from "../../utils/safeNavigate";

const viewMeta: Record<LibraryView, { aria: string; short: string; collapsed: string; empty: string }> = {
  active: { aria: "学习记录", short: "学习", collapsed: "学", empty: "你的课程会保存在这里" },
  archived: { aria: "已归档", short: "归档", collapsed: "档", empty: "暂无已归档课程" },
  trash: { aria: "回收站", short: "回收", collapsed: "收", empty: "回收站为空" },
};

export default function Sidebar({
  mobileOpen = false,
  onMobileClose,
}: {
  mobileOpen?: boolean;
  onMobileClose?: () => void;
} = {}) {
  const navigate = useOptionalNavigate();
  const pathname = useOptionalPathname();
  const [collapsed, setCollapsed] = useState(false);
  const [query, setQuery] = useState("");
  const view = useLectureLibraryStore((state) => state.view);
  const page = useLectureLibraryStore((state) => state.pages[state.view]);
  const counts = useLectureLibraryStore((state) => state.counts);
  const notice = useLectureLibraryStore((state) => state.notice);
  const pdfs = useHistoryStore((state) => state.pdfs);
  const settingsModel = useSettingsStore((state) => state.settings.model);

  useEffect(() => {
    void LibraryService.refresh(view);
  }, [view]);

  useEffect(() => {
    void LibraryService.refreshPDFs();
  }, []);

  const filteredItems = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return page.items;
    return page.items.filter((item) => item.title.toLowerCase().includes(q));
  }, [page.items, query]);

  function selectPDF(id: number) {
    if (useHistoryStore.getState().currentLectureId === id) {
      if (
        useLectureStore.getState().id === id &&
        usePDFStore.getState().currentPDF
      ) {
        usePDFStore.getState().open();
      } else {
        void LectureService.load(id);
      }
    } else {
      useHistoryStore.getState().selectLecture(id);
    }
    navigate(`/lecture/${id}`);
    onMobileClose?.();
  }

  function handleNav(to: string) {
    navigate(to);
    onMobileClose?.();
  }

  const isLectureRoute = pathname.startsWith("/lecture");
  const isPracticeRoute = pathname.startsWith("/practice");
  const isProfileRoute = pathname.startsWith("/profile");
  const isSettingsRoute = pathname === "/" || pathname.startsWith("/settings");

  return (
    <aside
      className={`leftSidebar${collapsed ? " collapsed" : ""}${mobileOpen ? " isMobileOpen" : ""}`}
      aria-label="课程与教材历史"
    >
      <header className="sidebarHeader">
        {!collapsed && (
          <button
            type="button"
            className="sidebarLogo"
            onClick={() => handleNav("/lecture")}
            title="返回课堂"
          >
            <span className="sidebarLogoIcon">
              <BrandEmblem size={15} />
            </span>
            <span className="sidebarLogoText">Professor AI</span>
          </button>
        )}
        <button
          type="button"
          className="iconButton"
          aria-label={collapsed ? "展开历史" : "收起历史"}
          aria-expanded={!collapsed}
          onClick={() => {
            if (mobileOpen && onMobileClose) {
              onMobileClose();
            } else {
              setCollapsed(!collapsed);
            }
          }}
        >
          {collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
        </button>
      </header>

      <div className="sidebarTopActions">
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
            onMobileClose?.();
            requestAnimationFrame(() =>
              document.querySelector<HTMLTextAreaElement>(".lecturePrompt")?.focus(),
            );
          }}
        >
          <Plus size={16} aria-hidden="true" />
          {!collapsed && <span>新建会话</span>}
        </button>

        {!collapsed && (
          <div className="sidebarSearch">
            <Search size={13} aria-hidden="true" />
            <input
              type="search"
              aria-label="搜索课程"
              placeholder="搜索课程或知识点…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
        )}
      </div>

      {!collapsed && page.loading && (
        <p className="sidebarEmpty" role="status">
          正在读取历史…
        </p>
      )}
      {!collapsed && page.error && (
        <p className="notice error" role="alert" style={{ margin: "0 10px 8px" }}>
          {page.error}{" "}
          <button
            type="button"
            className="textButton"
            disabled={page.loading}
            onClick={() => {
              void LibraryService.refresh(view);
              void LibraryService.refreshPDFs();
            }}
          >
            <RefreshCw size={12} />
            重试
          </button>
        </p>
      )}

      <div className="sidebarBody">
        <section className="sidebarSection">
          <div className="libraryViews" aria-label="课程分类">
            {(["active", "archived", "trash"] as LibraryView[]).map((category) => {
              const meta = viewMeta[category];
              return (
                <button
                  key={category}
                  type="button"
                  aria-label={meta.aria}
                  aria-pressed={view === category}
                  title={meta.aria}
                  onClick={() => useLectureLibraryStore.getState().setView(category)}
                >
                  {collapsed ? (
                    meta.collapsed
                  ) : (
                    <>
                      {meta.short} <span>{counts[category]}</span>
                    </>
                  )}
                </button>
              );
            })}
          </div>
          {!collapsed && view === "trash" && (
            <p className="libraryTrashNote">
              课程可恢复，文件仍保留；本操作不会释放磁盘空间。
            </p>
          )}
          {!collapsed && notice && (
            <p className="libraryNotice" role="status">
              {notice}
            </p>
          )}
          {!collapsed && !page.loading && !filteredItems.length && (
            <p className="sidebarEmpty">
              {query.trim() ? "没有匹配的课程" : viewMeta[view].empty}
            </p>
          )}
          {filteredItems.map((lecture) => (
            <LectureItem
              key={lecture.id}
              lecture={lecture}
              collapsed={collapsed}
              onSelect={onMobileClose}
            />
          ))}
          {page.cursor && !query.trim() && (
            <button
              type="button"
              className="textButton libraryLoadMore"
              disabled={page.loading}
              onClick={() => void LibraryService.loadMore(view)}
              aria-label="加载更多课程"
            >
              {collapsed ? "更多" : "加载更多"}
            </button>
          )}
        </section>

        <section className="sidebarSection">
          {!collapsed && (
            <h2 className="sidebarSectionHeading">
              <FileText size={13} />
              我的教材<span>{pdfs.length}</span>
            </h2>
          )}
          {!collapsed && !page.loading && !pdfs.length && (
            <p className="sidebarEmpty">添加 PDF，让课堂更贴近教材</p>
          )}
          {pdfs.map((pdf) => (
            <button
              type="button"
              className="sidebarItem pdfHistoryItem"
              key={pdf.id}
              title={pdf.filename}
              aria-label={`打开教材 ${pdf.filename}`}
              onClick={() => selectPDF(pdf.id)}
            >
              <FileText size={14} />
              {!collapsed && <span>{pdf.filename}</span>}
            </button>
          ))}
        </section>
      </div>

      <footer className="sidebarFooterNav" aria-label="工作台导航">
        <button
          type="button"
          className={`sidebarNavLink${isLectureRoute ? " isActive" : ""}`}
          title="课堂阅读"
          onClick={() => handleNav("/lecture")}
        >
          <BookOpen size={15} />
          {!collapsed && <span>课堂阅读</span>}
        </button>
        <button
          type="button"
          className={`sidebarNavLink${isPracticeRoute ? " isActive" : ""}`}
          title="课后练习"
          onClick={() => handleNav("/practice")}
        >
          <Target size={15} />
          {!collapsed && <span>课后练习</span>}
        </button>
        <button
          type="button"
          className={`sidebarNavLink${isProfileRoute ? " isActive" : ""}`}
          title="学习资料"
          onClick={() => handleNav("/profile")}
        >
          <UserRound size={15} />
          {!collapsed && <span>学习资料</span>}
        </button>
        <button
          type="button"
          className={`sidebarNavLink${isSettingsRoute ? " isActive" : ""}`}
          title="模型设置"
          onClick={() => handleNav("/")}
        >
          <Settings size={15} />
          {!collapsed && (
            <>
              <span>模型设置</span>
              {settingsModel && (
                <span className="sidebarNavBadge" title={settingsModel}>
                  {settingsModel.split("/").pop()}
                </span>
              )}
            </>
          )}
        </button>
        {!collapsed && (
          <div className="sidebarThemeWrap">
            <ThemeSwitcher />
          </div>
        )}
      </footer>
    </aside>
  );
}
