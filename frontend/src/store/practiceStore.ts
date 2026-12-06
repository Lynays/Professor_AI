import { create } from "zustand";
import {
  fetchLecturePractice,
  generatePractice,
  savePracticeAnswers,
  submitPractice,
} from "../api/practice";
import type { GeneratedPractice, PracticeResult } from "../api/practice";
import { errorMessage } from "../api/axios";
import LectureService from "../services/lectureService";
export interface PracticeSession {
  practice?: GeneratedPractice;
  answers: Record<number, string>;
  result?: PracticeResult;
  status?: string;
  loaded?: boolean;
  notice?: string;
  busy: "load" | "generate" | "submit" | "save" | null;
  error: string;
}
export const emptyPractice: PracticeSession = {
  answers: {},
  busy: null,
  error: "",
};
interface PracticeStore {
  sessions: Record<number, PracticeSession>;
  answer: (lectureId: number, questionId: number, value: string) => void;
  loadLatest: (lectureId: number, options?: { silent?: boolean; force?: boolean }) => Promise<void>;
  generate: (lectureId: number) => Promise<void>;
  saveForExternalReview: (lectureId: number) => Promise<void>;
  submit: (lectureId: number) => Promise<void>;
  clearLecture: (lectureId: number) => void;
}
export const usePracticeStore = create<PracticeStore>((set, get) => {
  const versions = new Map<number, number>();
  const loadSeq = new Map<number, number>();
  const pendingForceReload = new Set<number>();
  const bumpLoadSeq = (id: number) => {
    const next = (loadSeq.get(id) || 0) + 1;
    loadSeq.set(id, next);
    return next;
  };
  const drainPendingForceReload = (id: number, version: number) => {
    if ((versions.get(id) || 0) === version && pendingForceReload.delete(id)) {
      void get().loadLatest(id, { silent: true, force: true });
    }
  };
  const patch = (id: number, values: Partial<PracticeSession>) =>
    set((state) => ({
      sessions: {
        ...state.sessions,
        [id]: { ...(state.sessions[id] || emptyPractice), ...values },
      },
    }));
  return {
    sessions: {},
    clearLecture: (id) => {
      versions.set(id, (versions.get(id) || 0) + 1);
      loadSeq.delete(id);
      pendingForceReload.delete(id);
      set(state => { const sessions = { ...state.sessions }; delete sessions[id]; return { sessions }; });
    },
    answer: (id, questionId, value) => {
      const session = get().sessions[id];
      if (!session || session.busy || session.result) return;
      patch(id, { answers: { ...session.answers, [questionId]: value } });
    },
    loadLatest: async (id, options = {}) => {
      if (!id || typeof fetchLecturePractice !== "function") return;
      const existing = get().sessions[id];
      if (existing?.busy) {
        if (options.force) pendingForceReload.add(id);
        return;
      }
      if (!options.force && (existing?.loaded || existing?.practice)) return;
      if (options.force) {
        pendingForceReload.delete(id);
      }
      const version = versions.get(id) || 0;
      const seq = bumpLoadSeq(id);
      if (!options.silent) {
        patch(id, { busy: "load", error: "" });
      }
      try {
        const state = await fetchLecturePractice(id);
        if ((versions.get(id) || 0) !== version || (loadSeq.get(id) || 0) !== seq) return;
        const latest = state.latest;
        if (!latest) {
          patch(id, { loaded: true });
          return;
        }
        const currentSession = get().sessions[id];
        const samePractice = currentSession?.practice?.practice_id === latest.practice_id;
        const restoredAnswers: Record<number, string> = {};
        for (const q of latest.questions) {
          const saved = q.student_answer ?? "";
          if (samePractice && latest.status !== "submitted" && currentSession?.answers[q.id] !== undefined) {
            restoredAnswers[q.id] = currentSession.answers[q.id];
          } else if (saved) {
            restoredAnswers[q.id] = saved;
          }
        }
        const restoredResult: PracticeResult | undefined =
          latest.status === "submitted"
            ? {
                practice_id: latest.practice_id,
                score: latest.total_score,
                passed: latest.passed,
                explanation: latest.explanation,
                questions: latest.questions.map((q) => ({
                  question_id: q.id,
                  score: q.score ?? 0,
                  explanation: q.explanation ?? "",
                  reference_answer: q.reference_answer ?? "",
                })),
              }
            : undefined;
        patch(id, {
          practice: {
            practice_id: latest.practice_id,
            questions: latest.questions.map((q) => ({
              id: q.id,
              difficulty: q.difficulty,
              knowledge_point: q.knowledge_point,
              question: q.question,
            })),
          },
          answers: restoredAnswers,
          result: restoredResult,
          status: latest.status,
          loaded: true,
          notice:
            latest.status === "pending_review"
              ? "答案已保存，可在 Codex / AGY 中让助教批改；批改完成后本页会自动刷新成绩单。"
              : "",
        });
      } catch (error) {
        if ((versions.get(id) || 0) !== version) return;
        if (!options.silent) {
          if ((error as { response?: { status?: number } })?.response?.status === 404) {
            if (!await LectureService.verifyAccess(id)) return;
          }
          if ((versions.get(id) || 0) === version) patch(id, { error: errorMessage(error), loaded: true });
        }
      } finally {
        if (!options.silent && (versions.get(id) || 0) === version) {
          patch(id, { busy: null });
          drainPendingForceReload(id, version);
        }
      }
    },
    generate: async (id) => {
      if (!id || get().sessions[id]?.busy) return;
      const version = versions.get(id) || 0;
      bumpLoadSeq(id);
      patch(id, { busy: "generate", error: "", notice: "" });
      try {
        const practice = await generatePractice(id);
        if ((versions.get(id) || 0) !== version) return;
        bumpLoadSeq(id);
        patch(id, {
          practice,
          answers: {},
          result: undefined,
          status: "generated",
          loaded: true,
          notice: "",
        });
      } catch (error) {
        if ((versions.get(id) || 0) !== version) return;
        if ((error as { response?: { status?: number } })?.response?.status === 404) {
          if (!await LectureService.verifyAccess(id)) return;
        }
        if ((versions.get(id) || 0) === version) patch(id, { error: errorMessage(error) });
      } finally {
        if ((versions.get(id) || 0) === version) {
          patch(id, { busy: null });
          drainPendingForceReload(id, version);
        }
      }
    },
    saveForExternalReview: async (id) => {
      const session = get().sessions[id];
      if (!session?.practice || session.busy || session.result) return;
      const version = versions.get(id) || 0;
      bumpLoadSeq(id);
      patch(id, { busy: "save", error: "", notice: "" });
      try {
        await savePracticeAnswers({
          practice_id: session.practice.practice_id,
          answers: session.practice.questions.map((q) => ({
            question_id: q.id,
            answer: session.answers[q.id] || "",
          })),
        });
        if ((versions.get(id) || 0) === version) {
          bumpLoadSeq(id);
          patch(id, {
            status: "pending_review",
            notice: "答案已保存，可在 Codex / AGY 中让助教批改；批改完成后本页会自动刷新成绩单。",
          });
        }
      } catch (error) {
        if ((versions.get(id) || 0) !== version) return;
        if ((error as { response?: { status?: number } })?.response?.status === 404) {
          if (!await LectureService.verifyAccess(id)) return;
        }
        if ((versions.get(id) || 0) === version) patch(id, { error: errorMessage(error) });
      } finally {
        if ((versions.get(id) || 0) === version) {
          patch(id, { busy: null });
          drainPendingForceReload(id, version);
        }
      }
    },
    submit: async (id) => {
      const session = get().sessions[id];
      if (!session?.practice || session.busy || session.result) return;
      const version = versions.get(id) || 0;
      bumpLoadSeq(id);
      patch(id, { busy: "submit", error: "", notice: "" });
      try {
        const result = await submitPractice({
          practice_id: session.practice.practice_id,
          answers: session.practice.questions.map((q) => ({
            question_id: q.id,
            answer: session.answers[q.id] || "",
          })),
        });
        if ((versions.get(id) || 0) === version) {
          bumpLoadSeq(id);
          patch(id, { result, status: "submitted", notice: "" });
        }
      } catch (error) {
        if ((versions.get(id) || 0) !== version) return;
        if ((error as { response?: { status?: number } })?.response?.status === 404) {
          if (!await LectureService.verifyAccess(id)) return;
        }
        if ((versions.get(id) || 0) === version) patch(id, { error: errorMessage(error) });
      } finally {
        if ((versions.get(id) || 0) === version) {
          patch(id, { busy: null });
          drainPendingForceReload(id, version);
        }
      }
    },
  };
});
