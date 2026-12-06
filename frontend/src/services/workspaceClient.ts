import api from "../api/axios";
import { fetchLectureDetail } from "../api/lecture";
import { useHistoryStore } from "../store/historyStore";
import { useLectureStore } from "../store/lectureStore";
import { usePracticeStore } from "../store/practiceStore";
import { useTaskStore } from "../store/taskStore";
import { createTabClientId, useWorkspaceStore } from "../store/workspaceStore";
import LectureService from "./lectureService";
import LibraryService from "./lectureLibraryService";

export const WORKSPACE_TAB_CHANNEL = "professorai-workspace-tabs";

type TabChannelMessage =
  | {
      type: "tab_hello";
      clientId: string;
      instanceId: string;
      startedAt: number;
    }
  | {
      type: "tab_conflict";
      clientId: string;
      targetInstanceId: string;
    }
  | {
      type: "tab_released";
      clientId: string;
      instanceId: string;
    };

type WorkspaceSSEPayload =
  | {
      type: "session_ready";
      client_id: string;
      session_token?: string;
    }
  | {
      type: "session_superseded";
    }
  | {
      type: "open_lecture" | "draft_attached";
      lecture_id: number;
      title?: string;
      status?: string;
      completed_units?: number;
      total_units?: number | null;
      label?: string;
      source_agent?: string;
    }
  | {
      type: "lecture_updated";
      lecture_id: number;
      title?: string;
      completed_units?: number;
      total_units?: number | null;
      label?: string;
    }
  | {
      type: "lecture_completed";
      lecture_id: number;
      title?: string;
    }
  | {
      type: "lecture_failed";
      lecture_id: number;
      title?: string;
      error?: string;
    }
  | {
      type: "library_updated";
      lecture_id?: number;
    }
  | {
      type: "practice_ready" | "practice_graded";
      lecture_id: number;
      practice_id?: number;
    };

function lectureIdFromPath(): number | null {
  if (typeof window === "undefined") return null;
  const match = window.location.pathname.match(/^\/lecture\/(\d+)$/);
  if (!match) return null;
  const parsed = Number(match[1]);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
}

function isWebTaskBusy(): boolean {
  const tasks = useTaskStore.getState();
  return tasks.submitting || tasks.activeTaskIds.length > 0;
}

function currentVisible(): boolean {
  if (typeof document === "undefined") return true;
  return document.visibilityState !== "hidden";
}

function currentViewingLectureId(): number | null {
  return (
    lectureIdFromPath() ??
    useHistoryStore.getState().currentLectureId ??
    (useLectureStore.getState().id || null)
  );
}

function isNotFoundError(error: unknown): boolean {
  return (error as { response?: { status?: number } })?.response?.status === 404;
}

class WorkspaceClient {
  private source: EventSource | null = null;
  private channel: BroadcastChannel | null = null;
  private tabInstanceId = "";
  private tabStartedAt = 0;
  private sessionToken: string | null = null;
  private releasedDraftId: number | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private stateTimer: ReturnType<typeof setTimeout> | null = null;
  private retryAttempt = 0;
  private active = false;
  private reconciling = false;
  private reconcileToken = 0;
  private hasDisconnected = false;
  private navigateFn: ((to: string) => void) | null = null;

  private reportStateNow(releaseLectureId: number | null = null): void {
    if (this.active && !this.sessionToken) return;
    const releaseDraft = releaseLectureId !== null;
    const { clientId, activeDraft } = useWorkspaceStore.getState();
    const webBusy = isWebTaskBusy();
    const busy = webBusy || (!releaseDraft && Boolean(activeDraft));
    const busyReason = webBusy
      ? "web_task"
      : !releaseDraft && activeDraft
        ? "mcp_draft"
        : "none";
    const url = `/workspace/clients/${encodeURIComponent(clientId)}/state`;
    const body = {
      busy,
      busy_reason: busyReason,
      lecture_id:
        currentViewingLectureId() ??
        (!releaseDraft ? (activeDraft?.lectureId ?? null) : null),
      visible: currentVisible(),
      release_draft: releaseDraft,
      ...(releaseDraft && { release_lecture_id: releaseLectureId }),
    };
    const request = this.sessionToken
      ? api.post(url, body, {
          headers: { "X-Workspace-Token": this.sessionToken },
        })
      : api.post(url, body);
    void request.catch(() => {
      // Presence reporting is best-effort; SSE reconnect will reconcile.
    });
  }

  private reconcilePracticeOnReconnect(viewingLectureId: number | null): void {
    const practiceState = usePracticeStore.getState();
    const ids = new Set<number>();
    for (const rawId of Object.keys(practiceState.sessions)) {
      const parsed = Number(rawId);
      if (Number.isInteger(parsed) && parsed > 0) {
        ids.add(parsed);
      }
    }
    const onPracticePage =
      typeof window !== "undefined" &&
      window.location.pathname.startsWith("/practice");
    if (onPracticePage && viewingLectureId !== null && viewingLectureId > 0) {
      ids.add(viewingLectureId);
    }
    for (const id of ids) {
      void practiceState.loadLatest(id, { silent: true, force: true });
    }
  }

  private postTabHello(): void {
    if (!this.channel || !this.active) return;
    try {
      this.channel.postMessage({
        type: "tab_hello",
        clientId: useWorkspaceStore.getState().clientId,
        instanceId: this.tabInstanceId,
        startedAt: this.tabStartedAt,
      } satisfies TabChannelMessage);
    } catch {
      // BroadcastChannel is best-effort for duplicate-tab deduplication.
    }
  }

  private rotateAndReconnect(previousClientId: string): void {
    if (!this.active) return;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.stateTimer) {
      clearTimeout(this.stateTimer);
      this.stateTimer = null;
    }
    this.reconciling = false;
    this.reconcileToken += 1;
    this.sessionToken = null;
    this.retryAttempt = 0;
    if (this.source) {
      this.source.close();
      this.source = null;
    }
    useWorkspaceStore.getState().setConnected(false);
    useWorkspaceStore.getState().rotateClientId();
    try {
      this.channel?.postMessage({
        type: "tab_released",
        clientId: previousClientId,
        instanceId: this.tabInstanceId,
      } satisfies TabChannelMessage);
    } catch {
      // Ignore BroadcastChannel post errors.
    }
    this.postTabHello();
    this.connect();
  }

  private handleTabMessage(msg: TabChannelMessage | null | undefined): void {
    if (!this.active || !msg || typeof msg !== "object") return;
    const myClientId = useWorkspaceStore.getState().clientId;
    if (msg.type === "tab_hello") {
      if (msg.clientId !== myClientId || msg.instanceId === this.tabInstanceId) {
        return;
      }
      const iWin =
        this.tabStartedAt < msg.startedAt ||
        (this.tabStartedAt === msg.startedAt &&
          this.tabInstanceId < msg.instanceId);
      if (iWin) {
        try {
          this.channel?.postMessage({
            type: "tab_conflict",
            clientId: myClientId,
            targetInstanceId: msg.instanceId,
          } satisfies TabChannelMessage);
        } catch {
          // Ignore BroadcastChannel post errors.
        }
      } else {
        this.rotateAndReconnect(myClientId);
      }
      return;
    }
    if (msg.type === "tab_conflict") {
      if (
        msg.targetInstanceId === this.tabInstanceId &&
        msg.clientId === myClientId
      ) {
        this.rotateAndReconnect(myClientId);
      }
      return;
    }
    if (msg.type === "tab_released") {
      if (
        msg.clientId === myClientId &&
        msg.instanceId !== this.tabInstanceId &&
        this.reconnectTimer
      ) {
        clearTimeout(this.reconnectTimer);
        this.reconnectTimer = null;
        this.retryAttempt = 0;
        this.connect();
      }
    }
  }

  private scheduleStateReport(): void {
    if (
      !this.active ||
      this.reconciling ||
      !this.sessionToken ||
      !this.source ||
      !useWorkspaceStore.getState().connected
    ) {
      return;
    }
    if (this.stateTimer) clearTimeout(this.stateTimer);
    this.stateTimer = setTimeout(() => {
      this.stateTimer = null;
      if (
        this.active &&
        !this.reconciling &&
        this.source &&
        useWorkspaceStore.getState().connected
      ) {
        this.reportStateNow();
      }
    }, 120);
  }

  private async reconcileOnOpen(
    source: EventSource,
    token: number,
    draftLectureId: number | null,
    viewingLectureId: number | null,
    wasReconnect: boolean,
  ): Promise<void> {
    const isStale = () =>
      !this.active || this.source !== source || this.reconcileToken !== token;
    let invalidatedLibrary = false;

    try {
      if (draftLectureId !== null) {
        const guard = LectureService.beginQuietRequest();
        try {
          const detail = await fetchLectureDetail(draftLectureId);
          if (isStale()) return;

          if (
            LectureService.isQuietRequestCurrent(
              draftLectureId,
              guard.seq,
              guard.startRevision,
            )
          ) {
            const ws = useWorkspaceStore.getState();
            if (detail.status !== "draft") {
              ws.clearActiveDraft(draftLectureId);
              if (detail.status === "failed") {
                ws.setDraftError(detail.error || "外部课程生成失败");
              }
              LectureService.applyQuietDetail(detail, guard);
              void LibraryService.invalidate();
              invalidatedLibrary = true;
            } else {
              if (ws.activeDraft?.lectureId === draftLectureId && detail.title) {
                ws.updateDraftProgress({
                  lectureId: draftLectureId,
                  title: detail.title,
                });
              }
              LectureService.applyQuietDetail(detail, guard);
              if (wasReconnect) {
                void LibraryService.invalidate();
                invalidatedLibrary = true;
              }
            }
          }
        } catch (error) {
          if (isStale()) return;
          if (isNotFoundError(error)) {
            useWorkspaceStore.getState().clearActiveDraft(draftLectureId);
            LectureService.clearSelection(draftLectureId, "课程已移入回收站或不可用");
            void LibraryService.invalidate();
            invalidatedLibrary = true;
          }
        }
      }

      if (
        viewingLectureId !== null &&
        viewingLectureId !== draftLectureId &&
        (wasReconnect ||
          (useLectureStore.getState().id === viewingLectureId &&
            useLectureStore.getState().status === "draft"))
      ) {
        await LectureService.refreshQuiet(viewingLectureId);
        if (isStale()) return;
      }

      if (wasReconnect) {
        if (!invalidatedLibrary) {
          void LibraryService.invalidate();
        }
        this.reconcilePracticeOnReconnect(viewingLectureId ?? draftLectureId);
      }
    } finally {
      if (this.reconcileToken === token) {
        this.reconciling = false;
        if (this.active && this.source === source) {
          this.reportStateNow();
        }
      }
    }
  }

  private handleEvent(payload: WorkspaceSSEPayload): void {
    const ws = useWorkspaceStore.getState();
    switch (payload.type) {
      case "session_ready": {
        if (payload.session_token) {
          this.sessionToken = payload.session_token;
          if (this.stateTimer) {
            clearTimeout(this.stateTimer);
            this.stateTimer = null;
          }
          if (this.releasedDraftId !== null) {
            this.reportStateNow(this.releasedDraftId);
          } else if (!this.reconciling && this.active && this.source) {
            this.reportStateNow();
          }
        }
        break;
      }
      case "session_superseded": {
        if (this.source) {
          this.source.close();
          this.source = null;
        }
        this.sessionToken = null;
        this.hasDisconnected = true;
        if (this.stateTimer) {
          clearTimeout(this.stateTimer);
          this.stateTimer = null;
        }
        useWorkspaceStore.getState().setConnected(false);
        if (!this.channel) {
          useWorkspaceStore.getState().rotateClientId();
        }
        if (this.active && !this.reconnectTimer) {
          const delay = Math.min(1000 * 2 ** this.retryAttempt, 15000);
          this.retryAttempt += 1;
          this.reconnectTimer = setTimeout(() => {
            this.reconnectTimer = null;
            this.connect();
          }, delay);
        }
        break;
      }
      case "open_lecture":
      case "draft_attached": {
        const lectureId = payload.lecture_id;
        // Registration can queue this attachment before the release POST reaches the server.
        if (payload.type === "draft_attached" && this.releasedDraftId === lectureId) break;
        this.releasedDraftId = null;
        if (payload.status === "draft" || payload.type === "draft_attached") {
          ws.setActiveDraft({
            lectureId,
            title: payload.title || "正在编写课程",
            completedUnits: payload.completed_units ?? 0,
            totalUnits: payload.total_units ?? null,
            label: payload.label || "正在准备编写课程…",
            sourceAgent: payload.source_agent || "外部大脑",
          });
        } else {
          ws.clearActiveDraft(lectureId);
        }
        useHistoryStore.getState().selectLecture(lectureId);
        const targetPath = `/lecture/${lectureId}`;
        if (typeof window === "undefined" || window.location.pathname !== targetPath) {
          this.navigateFn?.(targetPath);
        }
        void LibraryService.invalidate();
        if (useLectureStore.getState().id === lectureId) {
          void LectureService.refreshQuiet(lectureId);
        }
        break;
      }
      case "lecture_updated": {
        const lectureId = payload.lecture_id;
        if (ws.activeDraft?.lectureId === lectureId) {
          ws.updateDraftProgress({
            lectureId,
            ...(payload.title ? { title: payload.title } : {}),
            ...(payload.completed_units !== undefined
              ? { completedUnits: payload.completed_units }
              : {}),
            ...(payload.total_units !== undefined
              ? { totalUnits: payload.total_units }
              : {}),
            ...(payload.label ? { label: payload.label } : {}),
          });
        }
        const readingId = useLectureStore.getState().id;
        const selectedId = useHistoryStore.getState().currentLectureId;
        if (readingId === lectureId || selectedId === lectureId) {
          void LectureService.refreshQuiet(lectureId);
        }
        break;
      }
      case "lecture_completed": {
        const lectureId = payload.lecture_id;
        ws.clearActiveDraft(lectureId);
        this.reportStateNow();
        const readingId = useLectureStore.getState().id;
        const selectedId = useHistoryStore.getState().currentLectureId;
        if (readingId === lectureId || selectedId === lectureId) {
          void LectureService.refreshQuiet(lectureId);
        }
        void LibraryService.invalidate();
        break;
      }
      case "lecture_failed": {
        const lectureId = payload.lecture_id;
        ws.clearActiveDraft(lectureId);
        ws.setDraftError(payload.error || "外部课程生成失败");
        this.reportStateNow();
        void LibraryService.invalidate();
        break;
      }
      case "library_updated": {
        void LibraryService.invalidate();
        break;
      }
      case "practice_ready":
      case "practice_graded": {
        const lectureId = payload.lecture_id;
        const currentId =
          useLectureStore.getState().id ||
          useHistoryStore.getState().currentLectureId;
        if (
          currentId === lectureId ||
          Boolean(usePracticeStore.getState().sessions[lectureId])
        ) {
          void usePracticeStore
            .getState()
            .loadLatest(lectureId, { silent: true, force: true });
        }
        break;
      }
    }
  }

  private connect(): void {
    if (!this.active || typeof EventSource === "undefined") return;
    if (this.source) {
      this.source.close();
      this.source = null;
    }
    this.sessionToken = null;
    this.reconciling = false;
    const token = ++this.reconcileToken;
    const { clientId } = useWorkspaceStore.getState();
    const base = (api.defaults.baseURL || "/api").replace(/\/$/, "");
    const params = new URLSearchParams({
      client_id: clientId,
      visible: String(currentVisible()),
    });
    const viewing = currentViewingLectureId();
    if (viewing) {
      params.set("lecture_id", String(viewing));
    }
    const url = `${base}/workspace/events?${params.toString()}`;
    const source = new EventSource(url);
    this.source = source;

    source.onopen = () => {
      if (!this.active || this.source !== source) return;
      this.retryAttempt = 0;
      const wasReconnect = this.hasDisconnected;
      this.hasDisconnected = false;
      const draft = useWorkspaceStore.getState().activeDraft;
      const viewingId = currentViewingLectureId();
      const viewingDraft =
        viewingId !== null &&
        useLectureStore.getState().id === viewingId &&
        useLectureStore.getState().status === "draft";

      if (draft || viewingDraft || (wasReconnect && viewingId !== null)) {
        this.reconciling = true;
        if (this.stateTimer) {
          clearTimeout(this.stateTimer);
          this.stateTimer = null;
        }
        useWorkspaceStore.getState().setConnected(true);
        void this.reconcileOnOpen(
          source,
          token,
          draft?.lectureId ?? null,
          viewingId,
          wasReconnect,
        );
        return;
      }

      useWorkspaceStore.getState().setConnected(true);
      if (wasReconnect) {
        void LibraryService.invalidate();
        this.reconcilePracticeOnReconnect(viewingId);
      }
      this.reportStateNow();
    };

    source.onmessage = (event: MessageEvent) => {
      if (!this.active || this.source !== source) return;
      try {
        const payload = JSON.parse(String(event.data)) as WorkspaceSSEPayload;
        this.handleEvent(payload);
      } catch {
        // Ignore malformed events.
      }
    };

    source.onerror = () => {
      if (this.source !== source) return;
      source.close();
      this.source = null;
      this.sessionToken = null;
      this.hasDisconnected = true;
      if (this.stateTimer) {
        clearTimeout(this.stateTimer);
        this.stateTimer = null;
      }
      useWorkspaceStore.getState().setConnected(false);
      if (!this.active) return;
      const delay = Math.min(1000 * 2 ** this.retryAttempt, 15000);
      this.retryAttempt += 1;
      this.reconnectTimer = setTimeout(() => {
        this.reconnectTimer = null;
        this.connect();
      }, delay);
    };
  }

  start(navigate: (to: string) => void): () => void {
    this.navigateFn = navigate;
    this.active = true;
    this.retryAttempt = 0;
    this.reconciling = false;
    this.hasDisconnected = false;
    this.sessionToken = null;
    this.releasedDraftId = null;
    this.reconcileToken += 1;
    this.tabInstanceId = createTabClientId();
    this.tabStartedAt = Date.now();

    const openChannel = () => {
      if (this.channel || typeof BroadcastChannel === "undefined") return;
      try {
        const channel = new BroadcastChannel(WORKSPACE_TAB_CHANNEL);
        channel.onmessage = (event: MessageEvent<TabChannelMessage>) => {
          this.handleTabMessage(event.data);
        };
        this.channel = channel;
        this.postTabHello();
      } catch {
        this.channel = null;
      }
    };
    openChannel();

    const unsubTask = useTaskStore.subscribe(() => this.scheduleStateReport());
    const unsubWorkspace = useWorkspaceStore.subscribe(() =>
      this.scheduleStateReport(),
    );
    const unsubHistory = useHistoryStore.subscribe(() =>
      this.scheduleStateReport(),
    );
    const onVisibility = () => this.scheduleStateReport();
    const onPageHide = () => {
      if (this.source) {
        this.source.close();
        this.source = null;
      }
      this.sessionToken = null;
      this.hasDisconnected = true;
      useWorkspaceStore.getState().setConnected(false);
      if (this.channel) {
        this.channel.close();
        this.channel = null;
      }
    };
    const onPageShow = (event: PageTransitionEvent) => {
      if (!event.persisted || !this.active) return;
      openChannel();
      if (!this.source) {
        this.connect();
      }
    };
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onVisibility);
    }
    if (typeof window !== "undefined") {
      window.addEventListener("pagehide", onPageHide);
      window.addEventListener("pageshow", onPageShow);
    }

    this.connect();

    return () => {
      this.active = false;
      this.reconciling = false;
      this.hasDisconnected = false;
      this.sessionToken = null;
      this.releasedDraftId = null;
      this.reconcileToken += 1;
      this.navigateFn = null;
      if (this.reconnectTimer) {
        clearTimeout(this.reconnectTimer);
        this.reconnectTimer = null;
      }
      if (this.stateTimer) {
        clearTimeout(this.stateTimer);
        this.stateTimer = null;
      }
      if (this.source) {
        this.source.close();
        this.source = null;
      }
      if (this.channel) {
        this.channel.close();
        this.channel = null;
      }
      unsubTask();
      unsubWorkspace();
      unsubHistory();
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onVisibility);
      }
      if (typeof window !== "undefined") {
        window.removeEventListener("pagehide", onPageHide);
        window.removeEventListener("pageshow", onPageShow);
      }
      useWorkspaceStore.getState().setConnected(false);
    };
  }

  detachDraft(): void {
    const ws = useWorkspaceStore.getState();
    if (!ws.activeDraft) return;
    this.releasedDraftId = ws.activeDraft.lectureId;
    ws.clearActiveDraft();
    this.reportStateNow(this.releasedDraftId);
  }
}

export default new WorkspaceClient();
