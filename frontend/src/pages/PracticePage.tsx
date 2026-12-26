import { useEffect } from "react";
import { Link } from "react-router-dom";
import {
  BookOpen,
  Target,
  LoaderCircle,
  CheckCircle2,
  Plus,
} from "lucide-react";
import { useLectureStore } from "../store/lectureStore";
import { useHistoryStore } from "../store/historyStore";
import { usePracticeStore, emptyPractice } from "../store/practiceStore";
import { defaultSettings, useSettingsStore } from "../store/settingsStore";
import LectureService from "../services/lectureService";
import SettingsService from "../services/settingsService";
import PageHeader from "../components/ui/PageHeader";
import RichText from "../components/ui/RichText";

const difficulties: Record<string, string> = {
  easy: "基础",
  medium: "进阶",
  hard: "挑战",
};

export default function PracticePage() {
  const lectureId = useLectureStore((state) => state.id);
  const title = useLectureStore((state) => state.title);
  const status = useLectureStore((state) => state.status);
  const loading = useLectureStore((state) => state.detailLoading);
  const loadError = useLectureStore((state) => state.detailError);
  const selectedId = useHistoryStore((state) => state.currentLectureId);
  const settings = useSettingsStore((state) => state.settings);
  const session = usePracticeStore(
    (state) => state.sessions[lectureId] || emptyPractice,
  );
  const {
    practice,
    answers,
    result,
    busy,
    error,
    notice,
    status: practiceStatus,
    loaded,
  } = session;
  const canGradeInWeb =
    settings.provider === "ollama"
      ? Boolean(settings.model.trim())
      : Boolean(settings.hasApiKey && settings.model.trim());

  useEffect(() => {
    let active = true;
    SettingsService.load()
      .then((loadedSettings) => {
        if (active) useSettingsStore.getState().update(loadedSettings ?? defaultSettings);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (selectedId && useLectureStore.getState().id !== selectedId) {
      void LectureService.load(selectedId);
    }
    return () => LectureService.cancelLoad();
  }, [selectedId]);

  const answered =
    practice?.questions.filter((q) => answers[q.id]?.trim()).length || 0;
  const ready = Boolean(lectureId && status === "completed" && !loading);

  useEffect(() => {
    if (ready && lectureId && !loaded && !practice && !busy) {
      void usePracticeStore.getState().loadLatest(lectureId);
    }
  }, [ready, lectureId, loaded, practice, busy]);

  const circumference = 2 * Math.PI * 34;
  const scoreRatio = result ? Math.min(1, Math.max(0, result.score / 100)) : 0;

  return (
    <main className="formPage">
      <PageHeader
        title="课后练习"
        eyebrow="LEARNING CHECK"
        description={
          title
            ? `围绕「${title}」，把理解变成掌握。`
            : "完成一节课程后，检验你的学习成果。"
        }
      >
        <span className="pageIcon">
          <Target size={22} />
        </span>
      </PageHeader>

      {loading && (
        <p className="notice" role="status">
          正在加载课程…
        </p>
      )}
      {loadError && (
        <p className="notice error" role="alert">
          {loadError}
        </p>
      )}

      {!ready && !loading && (
        <section className="glassCard emptyState">
          <span className="emptyIcon">
            <BookOpen size={24} />
          </span>
          <h2>先选择一节已完成的课程</h2>
          <p>练习将根据课程内容生成，帮助你巩固知识。</p>
          <Link className="secondaryButton" to="/lecture">
            前往课程页
          </Link>
        </section>
      )}

      {ready && (
        <section className="glassCard practiceSummary">
          <div>
            <span className="eyebrow">LEARNING CHECK</span>
            <h2>{practice ? "你的练习" : "准备好检验理解了吗？"}</h2>
            <p className="muted">
              {practice
                ? `已作答 ${answered} / ${practice.questions.length} 题 · 题目与已保存答案会自动保留`
                : canGradeInWeb
                  ? "7 道题，覆盖基础、进阶与挑战。"
                  : "可在 Codex / AGY 中直接为本课生成 7 道练习题，或先在首页配置网页模型。"}
            </p>
          </div>
          <button
            type="button"
            className="primaryButton"
            disabled={Boolean(busy) || Boolean(practice && !result) || !canGradeInWeb}
            title={
              !canGradeInWeb
                ? "请先在首页配置网页模型，或通过 Codex / AGY 生成课后练习"
                : undefined
            }
            onClick={() => void usePracticeStore.getState().generate(lectureId)}
          >
            {busy === "generate" ? (
              <LoaderCircle className="spin" size={16} />
            ) : (
              <Plus size={16} />
            )}
            {busy === "generate"
              ? "正在生成…"
              : practice
                ? "生成新一轮练习"
                : "生成练习"}
          </button>
        </section>
      )}

      {ready && practice && practice.questions.length > 0 && (
        <nav className="practiceNavStrip" aria-label="题目快速导航">
          <div className="practiceNavPills">
            {practice.questions.map((q, i) => {
              const grade = result?.questions.find((g) => g.question_id === q.id);
              const hasAnswer = Boolean(answers[q.id]?.trim());
              const isLow = grade !== undefined && grade.score < 60;
              return (
                <button
                  key={q.id}
                  type="button"
                  className={`practiceNavPill${isLow ? " isLowScore" : hasAnswer || grade ? " isAnswered" : ""}`}
                  title={`跳至第 ${i + 1} 题`}
                  onClick={() =>
                    document
                      .getElementById(`practice-q-${q.id}`)
                      ?.scrollIntoView({ behavior: "smooth", block: "start" })
                  }
                >
                  {String(i + 1).padStart(2, "0")}
                </button>
              );
            })}
          </div>
          <span className="muted tabular">
            已完成 {answered} / {practice.questions.length}
          </span>
        </nav>
      )}

      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
      {!result && (notice || practiceStatus === "pending_review") && (
        <p className="notice" role="status">
          {notice ||
            "答案已保存，可在 Codex / AGY 中让助教批改；批改完成后本页会自动刷新成绩单。"}
        </p>
      )}

      {result && (
        <section className="glassCard scoreSummary" role="status">
          <div className="scoreRingWrap">
            <svg width="82" height="82" viewBox="0 0 82 82" aria-hidden="true">
              <circle
                cx="41"
                cy="41"
                r="34"
                fill="none"
                stroke="var(--pai-line-strong)"
                strokeWidth="5.5"
              />
              <circle
                cx="41"
                cy="41"
                r="34"
                fill="none"
                stroke="var(--pai-accent)"
                strokeWidth="5.5"
                strokeDasharray={circumference}
                strokeDashoffset={circumference * (1 - scoreRatio)}
                strokeLinecap="round"
                transform="rotate(-90 41 41)"
              />
            </svg>
            <div className="scoreValue">
              {result.score}
              <span> / 100</span>
            </div>
          </div>
          <div>
            <h2>
              <CheckCircle2 size={19} />
              {result.passed ? "本轮练习已通过" : "复习一下，再接再厉"}
            </h2>
            <RichText>{result.explanation}</RichText>
          </div>
        </section>
      )}

      {ready &&
        practice?.questions.map((q, i) => {
          const grade = result?.questions.find((g) => g.question_id === q.id);
          return (
            <section
              className="glassCard questionCard"
              id={`practice-q-${q.id}`}
              key={q.id}
            >
              <div className="questionMeta">
                <span className="questionNumber">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <span className={`tag difficulty-${q.difficulty}`}>
                  {difficulties[q.difficulty] || q.difficulty}
                </span>
                <span className="muted">{q.knowledge_point}</span>
                {grade && <span className="gradeTag">{grade.score} 分</span>}
              </div>
              <RichText>{q.question}</RichText>
              <label htmlFor={`answer-${q.id}`} className="answerLabel">
                你的答案
              </label>
              <textarea
                id={`answer-${q.id}`}
                aria-label={`第 ${i + 1} 题答案`}
                placeholder="写下你的思路和答案…"
                disabled={Boolean(busy) || Boolean(result)}
                value={answers[q.id] || ""}
                onChange={(e) =>
                  usePracticeStore
                    .getState()
                    .answer(lectureId, q.id, e.target.value)
                }
              />
              {grade && (
                <div className="answerFeedback">
                  <h3>解析</h3>
                  <RichText>{grade.explanation}</RichText>
                  <details>
                    <summary>查看参考答案</summary>
                    <RichText>{grade.reference_answer}</RichText>
                  </details>
                </div>
              )}
            </section>
          );
        })}

      {ready && practice && !result && (
        <div className="submitBar">
          <p className="muted">
            {canGradeInWeb
              ? "空答案计 0 分；提交后本轮答案将锁定。"
              : "当前网页未配置模型密钥，保存答案后可在 Codex / AGY 中让助教批改并回写成绩单。"}
          </p>
          <div className="submitActions">
            {canGradeInWeb ? (
              <>
                <button
                  type="button"
                  className="secondaryButton"
                  disabled={Boolean(busy)}
                  onClick={() =>
                    void usePracticeStore.getState().saveForExternalReview(lectureId)
                  }
                >
                  {busy === "save" && <LoaderCircle className="spin" size={16} />}
                  {busy === "save" ? "正在保存…" : "交由外部大脑批改"}
                </button>
                <button
                  type="button"
                  className="primaryButton"
                  disabled={Boolean(busy)}
                  onClick={() => void usePracticeStore.getState().submit(lectureId)}
                >
                  {busy === "submit" && <LoaderCircle className="spin" size={16} />}
                  {busy === "submit" ? "正在批改…" : "提交全部答案"}
                </button>
              </>
            ) : (
              <button
                type="button"
                className="primaryButton"
                disabled={Boolean(busy)}
                onClick={() =>
                  void usePracticeStore.getState().saveForExternalReview(lectureId)
                }
              >
                {busy === "save" && <LoaderCircle className="spin" size={16} />}
                {busy === "save"
                  ? "正在保存…"
                  : practiceStatus === "pending_review"
                    ? "更新已保存答案"
                    : "保存答案（交由外部大脑批改）"}
              </button>
            )}
          </div>
        </div>
      )}

      {practice && (
        <p className="fieldHint">
          练习题目、已保存答案与批改成绩均已保存在本地数据库中，刷新页面不会丢失。
        </p>
      )}
    </main>
  );
}
