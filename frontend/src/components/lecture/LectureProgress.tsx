import { LoaderCircle, Check, Circle } from "lucide-react";
import { useLectureStore } from "../../store/lectureStore";
export default function LectureProgress() {
  const progress = useLectureStore((state) => state.progress);
  const loading = useLectureStore((state) => state.loading);
  if (!progress.error && !loading) return null;
  const current =
    progress.steps[progress.completedCount] ||
    (progress.steps.length ? "正在保存课程…" : "正在准备课程…");
  return (
    <section className="lectureProgress">
      {progress.error ? (
        <p className="notice error" role="alert">
          {progress.error}
        </p>
      ) : (
        <>
          <div className="progressHeading" role="status">
            <LoaderCircle size={17} className="spin" />
            <span>{current}</span>
            <span className="muted">
              {progress.completedCount} / {progress.steps.length || "…"}
            </span>
          </div>
          {progress.steps.length > 0 && (
            <>
              <progress
                value={progress.completedCount}
                max={progress.steps.length}
                aria-label="课程生成进度"
              />
              <details>
                <summary>查看生成步骤</summary>
                <ul className="lectureProgressList">
                  {progress.steps.map((label, index) => (
                    <li
                      key={index}
                      className={`lectureProgressItem${index < progress.completedCount ? " done" : ""}`}
                    >
                      {index < progress.completedCount ? (
                        <Check size={14} />
                      ) : (
                        <Circle size={12} />
                      )}
                      <span>{label}</span>
                    </li>
                  ))}
                </ul>
              </details>
            </>
          )}
        </>
      )}
    </section>
  );
}
