import { LoaderCircle, Check, Circle } from "lucide-react";
import { useHistoryStore } from "../../store/historyStore";
import { useLectureStore } from "../../store/lectureStore";
import { useTaskStore } from "../../store/taskStore";
export default function LectureProgress() {
  const detailError = useLectureStore((state) => state.detailError);
  const readingId = useLectureStore((state) => state.id);
  const readingWarning = useLectureStore((state) => state.reviewWarning);
  const selectedLectureId = useHistoryStore((state) => state.currentLectureId);
  const submitting = useTaskStore((state) => state.submitting);
  const submissionError = useTaskStore((state) => state.submissionError);
  const currentTaskId = useTaskStore((state) => state.currentTaskId);
  const task = useTaskStore((state) => currentTaskId ? state.tasksById[currentTaskId] : undefined);
  const progress = task || { steps: [], completedCount: 0, error: null, status: "failed", connectionState: "connecting" };
  const error = progress.error || submissionError;
  const loading = submitting || task?.status === "queued" || task?.status === "running";
  const currentLectureId = selectedLectureId ?? readingId;
  const canShowReviewWarning = task?.status === "completed" && task.lectureId != null
    && (!currentLectureId || task.lectureId === currentLectureId);
  const reviewWarning = canShowReviewWarning && !(task.lectureId === readingId && readingWarning)
    ? task.reviewWarning : null;
  if (!error && !loading && task?.status !== "completed") return detailError ? <p className="notice error" role="alert">{detailError}</p> : null;
  const current =
    progress.steps[progress.completedCount] ||
    (task?.status === "completed" ? "课程已生成" : progress.steps.length ? "正在保存课程…" : "正在准备课程…");
  return (
    <>
      {detailError && <p className="notice error" role="alert">{detailError}</p>}
      <section className="lectureProgress">
      {error ? (
        <p className="notice error" role="alert">
          {error}
        </p>
      ) : (
        <>
          <div className="progressHeading" role="status">
            {task?.status === "completed" ? <Check size={17} /> : <LoaderCircle size={17} className="spin" />}
            <span>{current}</span>
            {loading && task?.connectionState === "polling" && <span className="muted">正在核对任务状态…</span>}
            {loading && task?.connectionState === "offline" && <span className="muted">网络已断开，恢复后继续连接</span>}
            <span className="muted">
              {progress.completedCount} / {progress.steps.length || (loading ? "…" : 0)}
            </span>
          </div>
          {reviewWarning && <p className="notice reviewWarning" role="status">{reviewWarning}</p>}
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
    </section></>
  );
}
