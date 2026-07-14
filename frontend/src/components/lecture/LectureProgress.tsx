import { useLectureStore } from "../../store/lectureStore";

export default function LectureProgress() {

    const progress = useLectureStore(state => state.progress);
    const loading = useLectureStore(state => state.loading);

    if (!loading || progress.steps.length === 0) {
        return null;
    }

    return (
        <div className="lectureProgress">

            {progress.error && (
                <div className="lectureProgressError">
                    出错了：{progress.error}
                </div>
            )}

            <ul className="lectureProgressList">

                {progress.steps.map((label, index) => {

                    const isDone = index < progress.completedCount;
                    const isActive = index === progress.completedCount && !progress.error;

                    return (
                        <li
                            key={index}
                            className={
                                "lectureProgressItem" +
                                (isDone ? " done" : "") +
                                (isActive ? " active" : "")
                            }
                        >
                            <span className="lectureProgressIcon">
                                {isDone ? "✓" : isActive ? "⟳" : "○"}
                            </span>
                            <span className="lectureProgressLabel">
                                {label}
                            </span>
                        </li>
                    );

                })}

            </ul>

        </div>
    );
}
