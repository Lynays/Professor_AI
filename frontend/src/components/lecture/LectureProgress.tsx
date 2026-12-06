import { LoaderCircle, Check, Circle } from "lucide-react";
import { useHistoryStore } from "../../store/historyStore";
import { useLectureStore } from "../../store/lectureStore";
import { useTaskStore } from "../../store/taskStore";
import { useWorkspaceStore } from "../../store/workspaceStore";
import WorkspaceClient from "../../services/workspaceClient";
export default function LectureProgress() {
  const detailError = useLectureStore((state) => state.detailError);
  const readingId = useLectureStore((state) => state.id);
  const readingWarning = useLectureStore((state) => state.reviewWarning);
  const selectedLectureId = useHistoryStore((state) => state.currentLectureId);
  const submitting = useTaskStore((state) => state.submitting);
  const submissionError = useTaskStore((state) => state.submissionError);
  const currentTaskId = useTaskStore((state) => state.currentTaskId);
  const task = useTaskStore((state) => currentTaskId ? state.tasksById[currentTaskId] : undefined);
  const activeDraft = useWorkspaceStore((state) => state.activeDraft);
  const draftError = useWorkspaceStore((state) => state.draftError);
  const progress = task || { steps: [], completedCount: 0, error: null, status: "failed", connectionState: "connecting" };
  const error = progress.error || submissionError;
  const loading = submitting || task?.status === "queued" || task?.status === "running";
  const currentLectureId = selectedLectureId ?? readingId;
  const showDraft = Boolean(
    activeDraft && (!currentLectureId || activeDraft.lectureId === currentLectureId),
  );
  const canShowReviewWarning = task?.status === "completed" && task.lectureId != null
    && (!currentLectureId || task.lectureId === currentLectureId);
  const reviewWarning = canShowReviewWarning && !(task.lectureId === readingId && readingWarning)
    ? task.reviewWarning : null;
  const hasWebTaskBanner = Boolean(error || loading || task?.status === "completed");
  if (!hasWebTaskBanner && !showDraft && !draftError) {
    return detailError ? <p className="notice error" role="alert">{detailError}</p> : null;
  }
  const current =
    progress.steps[progress.completedCount] ||
    (task?.status === "completed" ? "课程已生成" : progress.steps.length ? "正在保存课程…" : "正在准备课程…");
  return (
    <>
      {detailError && <p className="notice error" role="alert">{detailError}</p>}
      {draftError && !error && <p className="notice error" role="alert">{draftError}</p>}
      {showDraft && activeDraft && (
        <section className="lectureProgress" aria-label="外部大脑编写进度">
          <div className="progressHeading" role="status">
            <LoaderCircle size={17} className="spin" />
            <span>
              {activeDraft.sourceAgent} 正在编写课程 · 第 {activeDraft.completedUnits}
              {activeDraft.totalUnits ? ` / ${activeDraft.totalUnits}` : ""} 单元（{activeDraft.label}）
            </span>
            <button
              type="button"
              className="textButton draftDetachButton"
              onClick={() => WorkspaceClient.detachDraft()}
            >
              释放此窗口（转后台继续）
            </button>
          </div>
          {activeDraft.totalUnits && activeDraft.totalUnits > 0 ? (
            <progress
              value={activeDraft.completedUnits}
              max={activeDraft.totalUnits}
              aria-label="外部课程编写进度"
            />
          ) : null}
        </section>
      )}
      {hasWebTaskBanner && (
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
    </section>
      )}</>
  );
}
