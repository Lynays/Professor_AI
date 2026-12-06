import { create } from "zustand";

export interface ActiveDraft {
  lectureId: number;
  title: string;
  completedUnits: number;
  totalUnits: number | null;
  label: string;
  sourceAgent: string;
}

export const WORKSPACE_TAB_ID_KEY = "professorai-workspace-tab-id";

export function createTabClientId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `tab-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

// Store clientId in sessionStorage (strictly per-tab, never localStorage) so sibling tabs
// stay distinct while F5 refresh in the same tab preserves identity and rebinds draft leases.
export function resolveTabClientId(): string {
  try {
    if (typeof sessionStorage !== "undefined") {
      const existing = sessionStorage.getItem(WORKSPACE_TAB_ID_KEY);
      if (existing && existing.trim()) {
        return existing;
      }
      const fresh = createTabClientId();
      sessionStorage.setItem(WORKSPACE_TAB_ID_KEY, fresh);
      return fresh;
    }
  } catch {
    // Fallback to in-memory UUID when sessionStorage is unavailable.
  }
  return createTabClientId();
}

const TAB_CLIENT_ID = resolveTabClientId();

interface WorkspaceStore {
  clientId: string;
  connected: boolean;
  activeDraft: ActiveDraft | null;
  draftError: string | null;
  setConnected: (connected: boolean) => void;
  setActiveDraft: (draft: ActiveDraft | null) => void;
  updateDraftProgress: (
    patch: Partial<Omit<ActiveDraft, "lectureId">> & { lectureId: number },
  ) => void;
  clearActiveDraft: (lectureId?: number) => void;
  setDraftError: (message: string | null) => void;
  rotateClientId: () => string;
  reset: () => void;
}

export const useWorkspaceStore = create<WorkspaceStore>((set) => ({
  clientId: TAB_CLIENT_ID,
  connected: false,
  activeDraft: null,
  draftError: null,
  setConnected: (connected) => set({ connected }),
  setActiveDraft: (activeDraft) => set({ activeDraft, draftError: null }),
  updateDraftProgress: ({ lectureId, ...patch }) =>
    set((state) => {
      if (!state.activeDraft || state.activeDraft.lectureId !== lectureId) {
        return state;
      }
      return {
        activeDraft: {
          ...state.activeDraft,
          ...patch,
        },
      };
    }),
  clearActiveDraft: (lectureId) =>
    set((state) => {
      if (lectureId !== undefined && state.activeDraft?.lectureId !== lectureId) {
        return state;
      }
      return { activeDraft: null };
    }),
  setDraftError: (draftError) => set({ draftError }),
  rotateClientId: () => {
    const fresh = createTabClientId();
    try {
      if (typeof sessionStorage !== "undefined") {
        sessionStorage.setItem(WORKSPACE_TAB_ID_KEY, fresh);
      }
    } catch {
      // Ignore storage errors and keep fresh ID in memory.
    }
    set({ clientId: fresh });
    return fresh;
  },
  reset: () =>
    set({
      connected: false,
      activeDraft: null,
      draftError: null,
    }),
}));
