import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  FileText,
  ListTree,
  Maximize2,
  Menu,
  MessageCircle,
  Minimize2,
  Plus,
} from "lucide-react";
import Sidebar from "../components/sidebar/Sidebar";
import LectureInput from "../components/lecture/lectureInput";
import MarkdownViewer from "../components/markdown/MarkdownViewer";
import OutlineRail from "../components/markdown/OutlineRail";
import ChatWindow from "../components/chat/ChatWindow";
import LectureProgress from "../components/lecture/LectureProgress";
import FontSizeControl from "../components/ui/FontSizeControl";
import { useAppShell } from "../layouts/appShellContext";
import { usePDFStore } from "../store/pdfStore";
import { useHistoryStore } from "../store/historyStore";
import { useLectureStore } from "../store/lectureStore";
import LectureService from "../services/lectureService";
import SettingsService from "../services/settingsService";
import { defaultSettings, useSettingsStore } from "../store/settingsStore";
import { useLectureLibraryStore } from "../store/lectureLibraryStore";
import { useComposerStore } from "../store/composerStore";
import { CiteVisual, type Reference } from "../components/interactive/visualContext";
import { useChatStore } from "../store/chatStore";
import WorkspaceClient from "../services/workspaceClient";

const PDFViewer = lazy(() => import("../components/pdf/PDFViewer"));

export default function LecturePage() {
  const { lectureId: lectureIdParam } = useParams<{ lectureId?: string }>();
  const routeLectureId =
    lectureIdParam && /^\d+$/.test(lectureIdParam) && Number(lectureIdParam) > 0
      ? Number(lectureIdParam)
      : undefined;

  const navigate = useNavigate();
  const { insideShell, mobileNavOpen, openMobileNav, zen, setZen } = useAppShell();
  const [localZen, setLocalZen] = useState(false);
  const isZen = insideShell ? zen : localZen;
  const setFocusMode = insideShell ? setZen : setLocalZen;
  const toggleZen = () => setFocusMode(!isZen);

  const sessionRevision = useComposerStore((state) => state.sessionRevision);
  const showPDF = usePDFStore((state) => state.showPDF);
  const pdf = usePDFStore((state) => state.currentPDF);
  const currentLectureId = useHistoryStore((state) => state.currentLectureId);
  const lectureTitle = useLectureStore((state) => state.title);
  const lectureMarkdown = useLectureStore((state) => state.markdown);
  const sections = useLectureStore((state) => state.sections);
  const archived = useLectureLibraryStore((state) =>
    currentLectureId ? state.entities[currentLectureId]?.lifecycle === "archived" : false,
  );

  const [chatCollapsed, setChatCollapsed] = useState(false);
  const [tocHidden, setTocHidden] = useState(false);
  const [tocMobileOpen, setTocMobileOpen] = useState(false);
  const lectureId = useLectureStore((state) => state.id);
  const [scrollState, setScrollState] = useState<{
    lectureId: number;
    pct: number;
    sectionId: number | null;
  }>({ lectureId: 0, pct: 0, sectionId: null });
  const progressPct =
    sections.length && scrollState.lectureId === lectureId ? scrollState.pct : 0;
  const activeSectionId =
    sections.length === 0
      ? null
      : scrollState.lectureId === lectureId && scrollState.sectionId !== null
        ? scrollState.sectionId
        : sections[0].id;

  const [chatWidth, setChatWidth] = useState<number | null>(null);
  const [pdfWidth, setPdfWidth] = useState<number | null>(null);
  const [draggingSplit, setDraggingSplit] = useState<"pdf" | "chat" | null>(null);

  const inputRef = useRef<HTMLTextAreaElement>(null);
  const pdfWrapRef = useRef<HTMLDivElement>(null);
  const chatWrapRef = useRef<HTMLElement>(null);
  const [focusRequest, setFocusRequest] = useState(0);

  const focusChat = useCallback(() => {
    setFocusMode(false);
    setChatCollapsed(false);
    setFocusRequest((n) => n + 1);
  }, [setFocusMode]);

  const cite = useCallback((reference: Reference) => {
    useChatStore.getState().setPending(reference);
    focusChat();
  }, [focusChat]);

  useLayoutEffect(() => {
    if (!focusRequest) return;
    inputRef.current?.focus({ preventScroll: true });
    inputRef.current?.scrollIntoView?.({ block: "center" });
  }, [focusRequest]);

  useEffect(() => {
    let active = true;
    SettingsService.load()
      .then((settings) => {
        if (active) useSettingsStore.getState().update(settings ?? defaultSettings);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (routeLectureId && useHistoryStore.getState().currentLectureId !== routeLectureId) {
      useHistoryStore.getState().selectLecture(routeLectureId);
    }
  }, [routeLectureId]);

  useEffect(() => {
    if (currentLectureId && useLectureStore.getState().id !== currentLectureId) {
      void LectureService.load(currentLectureId);
    }
    return () => LectureService.cancelLoad();
  }, [currentLectureId]);

  // Resizable split drag handler
  function startResize(which: "pdf" | "chat", event: React.PointerEvent) {
    event.preventDefault();
    const target = which === "pdf" ? pdfWrapRef.current : chatWrapRef.current;
    if (!target) return;
    const startX = event.clientX;
    const startW = target.getBoundingClientRect().width;
    setDraggingSplit(which);
    document.body.style.userSelect = "none";
    document.body.style.cursor = "col-resize";

    const onMove = (e: PointerEvent) => {
      const dx = e.clientX - startX;
      if (which === "pdf") {
        setPdfWidth(Math.min(580, Math.max(250, Math.round(startW + dx))));
      } else {
        setChatWidth(Math.min(520, Math.max(280, Math.round(startW - dx))));
      }
    };
    const onUp = () => {
      setDraggingSplit(null);
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  }

  const hasLecture = Boolean(lectureMarkdown);
  const canShowOutline = sections.length > 0 && !isZen;
  const hasVisibleToc = canShowOutline && !tocHidden && !showPDF;

  return (
    <CiteVisual.Provider value={cite}>
      <div className={`lecturePage${isZen ? " isZen" : ""}`}>
        {!insideShell && <Sidebar />}

        <main className={`centerPanel${hasVisibleToc ? " hasVisibleToc" : ""}`}>
          <nav className="courseNav" aria-label="学习导航">
            <div className="courseNavLeft">
              {insideShell && (
                <button
                  type="button"
                  className="iconButton mobileOnlyBtn"
                  aria-label="打开课程目录"
                  onClick={openMobileNav}
                >
                  <Menu size={17} />
                </button>
              )}
              <span className="workspaceLabel" title={lectureTitle || "我的课堂"}>
                {lectureTitle || "我的课堂"}
              </span>
              {archived && <span className="lectureArchivedBadge">已归档</span>}
            </div>

            <div className="navActions">
              {insideShell && !mobileNavOpen && (
                <button
                  type="button"
                  className="iconButton mobileOnlyBtn"
                  aria-label="新建会话"
                  title="新建会话"
                  onClick={() => {
                    WorkspaceClient.detachDraft();
                    LectureService.newSession();
                    useComposerStore.getState().resetForNewSession();
                    useLectureLibraryStore.getState().setView("active");
                    navigate("/lecture");
                    requestAnimationFrame(() =>
                      document.querySelector<HTMLTextAreaElement>(".lecturePrompt")?.focus(),
                    );
                  }}
                >
                  <Plus size={16} />
                </button>
              )}

              {canShowOutline && (
                <button
                  type="button"
                  className="navButton hideOnMobile tocToggle"
                  aria-pressed={!tocHidden}
                  title="显示或隐藏章节大纲"
                  onClick={() => {
                    if (window.innerWidth <= 1200) {
                      setTocMobileOpen((v) => !v);
                    } else {
                      setTocHidden((v) => !v);
                    }
                  }}
                >
                  <ListTree size={15} />
                  <span>目录</span>
                </button>
              )}

              {pdf && (
                <button
                  type="button"
                  className="navButton"
                  aria-pressed={showPDF}
                  onClick={() =>
                    showPDF ? usePDFStore.getState().close() : usePDFStore.getState().open()
                  }
                >
                  <FileText size={15} />
                  <span>{showPDF ? "收起教材" : "查看教材"}</span>
                </button>
              )}

              <FontSizeControl />

              <button
                type="button"
                className="navButton hideOnMobile"
                aria-pressed={isZen}
                title={isZen ? "退出专注模式" : "专注阅读模式"}
                onClick={toggleZen}
              >
                {isZen ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
                <span>{isZen ? "退出专注" : "专注"}</span>
              </button>

              <span className="navDivider hideOnMobile" aria-hidden="true" />

              <button
                type="button"
                className="navButton"
                aria-label={chatCollapsed ? "展开问答" : "隐藏问答栏"}
                aria-pressed={!chatCollapsed}
                onClick={() => {
                  if (isZen && chatCollapsed) toggleZen();
                  setChatCollapsed((v) => !v);
                }}
              >
                <MessageCircle size={15} />
                <span className="hideOnMobile">问答</span>
              </button>
            </div>

            {hasLecture && (
              <div
                className="readingProgressBar"
                style={{ width: `${progressPct}%` }}
                aria-hidden="true"
              />
            )}
          </nav>

          <LectureProgress />

          <div className={`viewerArea${showPDF ? " withPDF" : ""}`}>
            {canShowOutline && (
              <OutlineRail
                activeSectionId={activeSectionId}
                progressPct={progressPct}
                hidden={tocHidden}
                mobileOpen={tocMobileOpen}
                onCloseMobile={() => setTocMobileOpen(false)}
                onFocusAsk={focusChat}
              />
            )}

            {showPDF && (
              <>
                <div
                  ref={pdfWrapRef}
                  className="pdfContainer"
                  style={pdfWidth ? { width: `${pdfWidth}px` } : undefined}
                >
                  <Suspense
                    fallback={
                      <div className="emptyState" role="status">
                        正在打开教材…
                      </div>
                    }
                  >
                    <PDFViewer embedded />
                  </Suspense>
                </div>
                <div
                  className={`splitHandle${draggingSplit === "pdf" ? " isDragging" : ""}`}
                  title="拖拽调整教材宽度（双击重置）"
                  onPointerDown={(e) => startResize("pdf", e)}
                  onDoubleClick={() => setPdfWidth(null)}
                />
              </>
            )}

            <MarkdownViewer
              onScrollMetrics={(pct, activeId) => {
                setScrollState({ lectureId, pct, sectionId: activeId });
              }}
            />
          </div>

          <LectureInput key={sessionRevision} hasLecture={hasLecture} />
        </main>

        {!chatCollapsed && !isZen && (
          <div
            className={`splitHandle${draggingSplit === "chat" ? " isDragging" : ""}`}
            title="拖拽调整问答宽度（双击重置）"
            onPointerDown={(e) => startResize("chat", e)}
            onDoubleClick={() => setChatWidth(null)}
          />
        )}

        <aside
          ref={chatWrapRef}
          className={`rightSidebar${chatCollapsed ? " collapsed" : ""}`}
          style={!chatCollapsed && chatWidth ? { width: `${chatWidth}px` } : undefined}
        >
          <ChatWindow
            inputRef={inputRef}
            collapsed={chatCollapsed}
            setCollapsed={setChatCollapsed}
          />
        </aside>
      </div>
    </CiteVisual.Provider>
  );
}
