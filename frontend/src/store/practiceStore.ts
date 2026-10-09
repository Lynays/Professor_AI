import { create } from "zustand";
import { generatePractice, submitPractice } from "../api/practice";
import type { GeneratedPractice, PracticeResult } from "../api/practice";
import { errorMessage } from "../api/axios";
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
}
export const usePracticeStore = create<PracticeStore>((set, get) => {
  const patch = (id: number, values: Partial<PracticeSession>) =>
    set((state) => ({
      sessions: {
        ...state.sessions,
        [id]: { ...(state.sessions[id] || emptyPractice), ...values },
      },
    }));
  return {
    sessions: {},
    answer: (id, questionId, value) => {
      const session = get().sessions[id];
      if (!session || session.busy || session.result) return;
      patch(id, { answers: { ...session.answers, [questionId]: value } });
    },
    generate: async (id) => {
      if (!id || get().sessions[id]?.busy) return;
      patch(id, { busy: "generate", error: "" });
      try {
        patch(id, {
          practice: await generatePractice(id),
          answers: {},
          result: undefined,
        });
      } catch (error) {
        patch(id, { error: errorMessage(error) });
      } finally {
        patch(id, { busy: null });
      }
    },
    submit: async (id) => {
      const session = get().sessions[id];
      if (!session?.practice || session.busy || session.result) return;
      patch(id, { busy: "submit", error: "" });
      try {
        const result = await submitPractice({
          practice_id: session.practice.practice_id,
          answers: session.practice.questions.map((q) => ({
            question_id: q.id,
            answer: session.answers[q.id] || "",
          })),
        });
        patch(id, { result });
      } catch (error) {
        patch(id, { error: errorMessage(error) });
      } finally {
        patch(id, { busy: null });
      }
    },
  };
});
