import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Settings, Target, UserRound, FileText } from "lucide-react";
import Sidebar from "../components/sidebar/Sidebar";
import LectureInput from "../components/lecture/lectureInput";
import MarkdownViewer from "../components/markdown/MarkdownViewer";
const PDFViewer = lazy(() => import("../components/pdf/PDFViewer"));
import ChatWindow from "../components/chat/ChatWindow";
import LectureProgress from "../components/lecture/LectureProgress";
import { usePDFStore } from "../store/pdfStore";
import { useHistoryStore } from "../store/historyStore";
import { useLectureStore } from "../store/lectureStore";
import LectureService from "../services/lectureService";
import SettingsService from "../services/settingsService";
import { defaultSettings, useSettingsStore } from "../store/settingsStore";
import { useLectureLibraryStore } from "../store/lectureLibraryStore";
import ThemeSwitcher from "../components/ui/ThemeSwitcher";
import { useComposerStore } from "../store/composerStore";
import { CiteVisual, type Reference } from "../components/interactive/visualContext";
import { useChatStore } from "../store/chatStore";

export default function LecturePage() {
  const { lectureId: lectureIdParam } = useParams<{ lectureId?: string }>();
  const routeLectureId =
    lectureIdParam && /^\d+$/.test(lectureIdParam) && Number(lectureIdParam) > 0
      ? Number(lectureIdParam)
      : undefined;
  const sessionRevision = useComposerStore((state) => state.sessionRevision);
  const showPDF = usePDFStore((state) => state.showPDF);
  const pdf = usePDFStore((state) => state.currentPDF);
  const currentLectureId = useHistoryStore((state) => state.currentLectureId);
  const archived = useLectureLibraryStore(state => currentLectureId ? state.entities[currentLectureId]?.lifecycle === "archived" : false);
  const [chatCollapsed, setChatCollapsed] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const [focusRequest, setFocusRequest] = useState(0);
  const cite = useCallback((reference: Reference) => {
    useChatStore.getState().setPending(reference);
    setChatCollapsed(false);
    setFocusRequest(n => n + 1);
  }, []);
  useLayoutEffect(() => {
    if (!focusRequest) return;
    inputRef.current?.focus({preventScroll: true});
    inputRef.current?.scrollIntoView?.({block: "center"});
  }, [focusRequest]);
  useEffect(() => {
    let active = true;
    SettingsService.load().then((settings) => {
      if (active) useSettingsStore.getState().update(settings ?? defaultSettings);
    }).catch(() => {});
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (routeLectureId && useHistoryStore.getState().currentLectureId !== routeLectureId) {
      useHistoryStore.getState().selectLecture(routeLectureId);
    }
  }, [routeLectureId]);
  useEffect(() => {
    if (currentLectureId && useLectureStore.getState().id !== currentLectureId)
      void LectureService.load(currentLectureId);
    return () => LectureService.cancelLoad();
  }, [currentLectureId]);
  return (
    <CiteVisual.Provider value={cite}><div className="lecturePage">
      <Sidebar />
      <main className="centerPanel">
        <nav className="courseNav" aria-label="学习导航">
          <span className="workspaceLabel">我的课堂</span>{archived && <span className="lectureArchivedBadge">已归档</span>}
          <div className="navActions">
            <ThemeSwitcher />
            {pdf && (
              <button
                className="navButton"
                aria-pressed={showPDF}
                onClick={() =>
                  showPDF
                    ? usePDFStore.getState().close()
                    : usePDFStore.getState().open()
                }
              >
                <FileText size={16} />
                <span>{showPDF ? "收起教材" : "查看教材"}</span>
              </button>
            )}
            <Link to="/practice">
              <Target size={16} />
              <span>课后练习</span>
            </Link>
            <Link to="/profile">
              <UserRound size={16} />
              <span>学习资料</span>
            </Link>
            <Link to="/" aria-label="模型设置">
              <Settings size={17} />
            </Link>
          </div>
        </nav>
        <LectureInput key={sessionRevision} />
        <LectureProgress />
        <div className={`viewerArea${showPDF ? " withPDF" : ""}`}>
          {showPDF && (
            <Suspense
              fallback={
                <div className="pdfContainer emptyState" role="status">
                  正在打开教材…
                </div>
              }
            >
              <PDFViewer />
            </Suspense>
          )}
          <MarkdownViewer />
        </div>
      </main>
      <aside className={`rightSidebar${chatCollapsed ? " collapsed" : ""}`}>
        <ChatWindow inputRef={inputRef} collapsed={chatCollapsed} setCollapsed={setChatCollapsed} />
      </aside>
    </div></CiteVisual.Provider>
  );
}
