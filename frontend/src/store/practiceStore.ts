import { create } from "zustand";
import { generatePractice, submitPractice } from "../api/practice";
import type { GeneratedPractice, PracticeResult } from "../api/practice";
import { errorMessage } from "../api/axios";
import LectureService from "../services/lectureService";
export interface PracticeSession {
  practice?: GeneratedPractice;
  answers: Record<number, string>;
  result?: PracticeResult;
  busy: "generate" | "submit" | null;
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
  generate: (lectureId: number) => Promise<void>;
  submit: (lectureId: number) => Promise<void>;
  clearLecture: (lectureId: number) => void;
}
export const usePracticeStore = create<PracticeStore>((set, get) => {
  const versions = new Map<number, number>();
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
      set(state => { const sessions = { ...state.sessions }; delete sessions[id]; return { sessions }; });
    },
    answer: (id, questionId, value) => {
      const session = get().sessions[id];
      if (!session || session.busy || session.result) return;
      patch(id, { answers: { ...session.answers, [questionId]: value } });
    },
    generate: async (id) => {
      if (!id || get().sessions[id]?.busy) return;
      const version = versions.get(id) || 0;
      patch(id, { busy: "generate", error: "" });
      try {
        const practice = await generatePractice(id);
        if ((versions.get(id) || 0) !== version) return;
        patch(id, {
          practice,
          answers: {},
          result: undefined,
        });
      } catch (error) {
        if ((versions.get(id) || 0) !== version) return;
        if ((error as { response?: { status?: number } })?.response?.status === 404) {
          if (!await LectureService.verifyAccess(id)) return;
        }
        if ((versions.get(id) || 0) === version) patch(id, { error: errorMessage(error) });
      } finally {
        if ((versions.get(id) || 0) === version) patch(id, { busy: null });
      }
    },
    submit: async (id) => {
      const session = get().sessions[id];
      if (!session?.practice || session.busy || session.result) return;
      const version = versions.get(id) || 0;
      patch(id, { busy: "submit", error: "" });
      try {
        const result = await submitPractice({
          practice_id: session.practice.practice_id,
          answers: session.practice.questions.map((q) => ({
            question_id: q.id,
            answer: session.answers[q.id] || "",
          })),
        });
        if ((versions.get(id) || 0) === version) patch(id, { result });
      } catch (error) {
        if ((versions.get(id) || 0) !== version) return;
        if ((error as { response?: { status?: number } })?.response?.status === 404) {
          if (!await LectureService.verifyAccess(id)) return;
        }
        if ((versions.get(id) || 0) === version) patch(id, { error: errorMessage(error) });
      } finally {
        if ((versions.get(id) || 0) === version) patch(id, { busy: null });
      }
    },
  };
});
