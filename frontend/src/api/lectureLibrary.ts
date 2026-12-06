import api, { errorMessage } from "./axios";
export type LibraryView = "active" | "archived" | "trash";
export type LifecycleAction = "archive" | "unarchive" | "trash" | "restore";
export interface LectureLibraryItem {
  id: number;
  title: string;
  status: string;
  lifecycle: "active" | "archived" | "trashed";
  created_at: string;
  archived_at: string | null;
  deleted_at: string | null;
  lifecycle_revision: number;
  allowed_actions: LifecycleAction[];
  blocked_reason: string | null;
  source_type?: string;
  source_agent?: string | null;
}
export interface LectureLibraryResponse {
  items: LectureLibraryItem[];
  next_cursor: string | null;
  counts: Record<LibraryView, number>;
}
export async function fetchLectureLibrary(view: LibraryView, cursor?: string): Promise<LectureLibraryResponse> {
  return (await api.get("/lecture-library", { params: { view, limit: 30, cursor } })).data;
}
export async function changeLectureLifecycle(id: number, action: LifecycleAction, expected_revision: number): Promise<{ success: true; lecture: LectureLibraryItem }> {
  return (await api.patch(`/lecture/${id}/lifecycle`, { action, expected_revision })).data;
}
export function libraryError(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: { message?: unknown } } } })?.response?.data?.detail;
  return typeof detail?.message === "string" ? detail.message : errorMessage(error);
}
