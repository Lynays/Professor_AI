import { useCallback, useEffect, useRef, useState } from "react";
import {
  BookOpen,
  FileText,
  PanelLeftClose,
  PanelLeftOpen,
  Sparkles,
  RefreshCw,
} from "lucide-react";
import LectureItem from "./LectureItem";
import { useHistoryStore } from "../../store/historyStore";
import { useLectureStore } from "../../store/lectureStore";
import { usePDFStore } from "../../store/pdfStore";
import { fetchLectureHistory, fetchPDFHistory } from "../../api/history";
import LectureService from "../../services/lectureService";
export default function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const lectures = useHistoryStore((state) => state.lectures);
  const pdfs = useHistoryStore((state) => state.pdfs);
  const active = useRef(false);
  const version = useRef(0);
  const load = useCallback(() => {
    const request = ++version.current;
    return Promise.allSettled([fetchLectureHistory(), fetchPDFHistory()]).then(
      (results) => {
        if (!active.current || request !== version.current) return;
        if (results[0].status === "fulfilled")
          useHistoryStore.getState().setLectures(results[0].value);
        if (results[1].status === "fulfilled")
          useHistoryStore.getState().setPDFs(results[1].value);
        if (results.some((result) => result.status === "rejected"))
          setError("部分历史加载失败，请重试。");
        setLoading(false);
      },
    );
  }, []);
  useEffect(() => {
    const counter = version;
    active.current = true;
    void load();
    return () => {
      active.current = false;
      counter.current++;
    };
  }, [load]);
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
      {!collapsed && loading && (
        <p className="sidebarEmpty" role="status">
          正在读取历史…
        </p>
      )}
      {!collapsed && error && (
        <p className="notice error" role="alert">
          {error}
          <button
            className="textButton"
            disabled={loading}
            onClick={() => {
              setLoading(true);
              setError("");
              void load();
            }}
          >
            <RefreshCw size={13} />
            重试
          </button>
        </p>
      )}
      <div className="sidebarBody">
        <section className="sidebarSection">
          {!collapsed && (
            <h2 className="sidebarSectionHeading">
              <BookOpen size={15} />
              学习记录<span>{lectures.length}</span>
            </h2>
          )}
          {!collapsed && !loading && !lectures.length && (
            <p className="sidebarEmpty">你的课程会保存在这里</p>
          )}
          {lectures.map((lecture) => (
            <LectureItem
              key={lecture.id}
              lecture={lecture}
              collapsed={collapsed}
            />
          ))}
        </section>
        <section className="sidebarSection">
          {!collapsed && (
            <h2 className="sidebarSectionHeading">
              <FileText size={15} />
              我的教材<span>{pdfs.length}</span>
            </h2>
          )}
          {!collapsed && !loading && !pdfs.length && (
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
