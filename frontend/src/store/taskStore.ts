import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

export type LectureTaskStatus = "queued" | "running" | "completed" | "failed";
export type TaskConnectionState = "connecting" | "connected" | "polling" | "offline";

export interface LectureTask {
  taskId: string;
  status: LectureTaskStatus;
  steps: string[];
  completedCount: number;
  error: string | null;
  reviewWarning?: string | null;
  lectureId: number | null;
  connectionState: TaskConnectionState;
}

interface TaskStore {
  tasksById: Record<string, LectureTask>;
  activeTaskIds: string[];
  currentTaskId: string | null;
  submitting: boolean;
  submissionError: string | null;
  beginSubmission: () => void;
  endSubmission: (error?: string | null) => void;
  startTask: (taskId: string) => void;
  setSteps: (taskId: string, steps: string[]) => void;
  advance: (taskId: string, index: number) => void;
  setStatus: (taskId: string, status: LectureTaskStatus, values?: Partial<LectureTask>) => void;
  setConnectionState: (taskId: string, state: TaskConnectionState) => void;
  clearTask: (taskId: string) => void;
  dismissCurrentTask: () => void;
}

export const useTaskStore = create<TaskStore>()(
  persist(
    (set) => ({
      tasksById: {},
      activeTaskIds: [],
      currentTaskId: null,
      submitting: false,
      submissionError: null,
      beginSubmission: () => set({ submitting: true, submissionError: null }),
      endSubmission: (submissionError = null) => set({ submitting: false, submissionError }),
      startTask: (taskId) => set((state) => ({
        tasksById: {
          ...state.tasksById,
          [taskId]: {
            taskId, status: "queued", steps: [], completedCount: 0,
            error: null, lectureId: null, connectionState: "connecting",
          },
        },
        activeTaskIds: state.activeTaskIds.includes(taskId)
          ? state.activeTaskIds : [...state.activeTaskIds, taskId],
        currentTaskId: taskId,
        submissionError: null,
      })),
      setSteps: (taskId, steps) => set((state) => {
        const task = state.tasksById[taskId] || {
          taskId, status: "queued" as const, steps: [], completedCount: 0,
          error: null, lectureId: null, connectionState: "connecting" as const,
        };
        return { tasksById: { ...state.tasksById, [taskId]: { ...task, steps, completedCount: 0 } } };
      }),
      advance: (taskId, index) => set((state) => {
        const task = state.tasksById[taskId] || {
          taskId, status: "queued" as const, steps: [], completedCount: 0,
          error: null, lectureId: null, connectionState: "connecting" as const,
        };
        return { tasksById: { ...state.tasksById, [taskId]: {
          ...task, completedCount: Math.min(Math.max(task.completedCount, index + 1), task.steps.length),
        } } };
      }),
      setStatus: (taskId, status, values = {}) => set((state) => {
        const task = state.tasksById[taskId] || {
          taskId, status: "queued" as const, steps: [], completedCount: 0,
          error: null, lectureId: null, connectionState: "connecting" as const,
        };
        const activeTaskIds = status === "completed" || status === "failed"
          ? state.activeTaskIds.filter((id) => id !== taskId)
          : state.activeTaskIds.includes(taskId) ? state.activeTaskIds : [...state.activeTaskIds, taskId];
        return {
          tasksById: { ...state.tasksById, [taskId]: { ...task, ...values, taskId, status } },
          activeTaskIds,
        };
      }),
      setConnectionState: (taskId, connectionState) => set((state) => {
        const task = state.tasksById[taskId] || {
          taskId, status: "queued" as const, steps: [], completedCount: 0,
          error: null, lectureId: null, connectionState: "connecting" as const,
        };
        return { tasksById: { ...state.tasksById, [taskId]: { ...task, connectionState } } };
      }),
      clearTask: (taskId) => set((state) => {
        const tasksById = { ...state.tasksById };
        delete tasksById[taskId];
        return {
          tasksById,
          activeTaskIds: state.activeTaskIds.filter((id) => id !== taskId),
          currentTaskId: state.currentTaskId === taskId ? null : state.currentTaskId,
        };
      }),
      dismissCurrentTask: () => set({ currentTaskId: null, submissionError: null }),
    }),
    {
      name: "professorai-tasks",
      storage: createJSONStorage(() => sessionStorage),
      partialize: (state) => ({
        tasksById: state.tasksById,
        activeTaskIds: state.activeTaskIds,
        currentTaskId: state.currentTaskId,
      }),
    },
  ),
);
