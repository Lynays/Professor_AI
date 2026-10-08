import { BookOpen } from "lucide-react";
import { useHistoryStore } from "../../store/historyStore";
import type { LectureHistory } from "../../store/historyStore";
import { useLectureStore } from "../../store/lectureStore";
import LectureService from "../../services/lectureService";
function formatDate(value: string) {
  const iso = value.replace(" ", "T");
  const date = new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : `${iso}Z`);
  return Number.isNaN(date.valueOf())
    ? value
    : date.toLocaleString("zh-CN", {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
}
export default function LectureItem({
  lecture,
  collapsed,
}: {
  lecture: LectureHistory;
  collapsed: boolean;
}) {
  const selected = useHistoryStore((state) => state.currentLectureId);
  function select() {
    if (selected === lecture.id && useLectureStore.getState().id !== lecture.id)
      void LectureService.load(lecture.id);
    else useHistoryStore.getState().selectLecture(lecture.id);
  }
  return (
    <button
      className={`sidebarItem lectureHistoryItem${selected === lecture.id ? " activeSidebarItem" : ""}`}
      aria-pressed={selected === lecture.id}
      title={lecture.title}
      onClick={select}
    >
      {collapsed ? (
        <BookOpen size={18} />
      ) : (
        <>
          <span className="sidebarItemTitle">{lecture.title}</span>
          <time className="sidebarItemTime" dateTime={lecture.createdAt}>
            {formatDate(lecture.createdAt)}
          </time>
        </>
      )}
    </button>
  );
}
