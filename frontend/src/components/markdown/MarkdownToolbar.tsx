import { BookOpen } from "lucide-react";
import { useLectureStore } from "../../store/lectureStore";
export default function MarkdownToolbar() {
  const title = useLectureStore((state) => state.title);
  return (
    <header className="markdownToolbar">
      <span className="smallIcon">
        <BookOpen size={20} />
      </span>
      <div className="toolbarTitleWrapper">
        <h1 className="toolbarTitle">{title || "你的专属课堂"}</h1>
        <p className="toolbarSubtitle">
          {title ? "点击章节标题，聚焦问答范围" : "从一个好奇的问题开始"}
        </p>
      </div>
    </header>
  );
}
