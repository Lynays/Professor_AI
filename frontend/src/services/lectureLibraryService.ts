import { fetchLectureLibrary, changeLectureLifecycle, libraryError } from "../api/lectureLibrary";
import type { LectureLibraryItem, LibraryView, LifecycleAction } from "../api/lectureLibrary";
import { fetchPDFHistory } from "../api/history";
import { fetchLectureDetail } from "../api/lecture";
import { useLectureLibraryStore as store } from "../store/lectureLibraryStore";
import { useHistoryStore } from "../store/historyStore";
import LectureService from "./lectureService";

let pdfVersion = 0;
let countsVersion = 0;
let metadataVersion = 0;
let channel: BroadcastChannel | undefined;
const views: LibraryView[] = ["active", "archived", "trash"];
const is404 = (error: unknown) => (error as { response?: { status?: number } })?.response?.status === 404;
async function read(view: LibraryView, append = false) {
  const current = store.getState().pages[view];
  if (append && (current.loading || !current.cursor || !current.valid)) return;
  const version = current.version + 1;
  const countRequest = ++countsVersion;
  store.setState(state => ({ pages: { ...state.pages, [view]: { ...current, loading: true, error: "", version } } }));
  try {
    const data = await fetchLectureLibrary(view, append ? current.cursor! : undefined);
    if (store.getState().pages[view].version !== version) return;
    store.setState(state => {
      const items = append ? [...current.items, ...data.items.filter(item => !current.items.some(old => old.id === item.id))] : data.items;
      const entities = { ...state.entities };
      data.items.forEach(item => { entities[item.id] = item; });
      return { entities, ...(countRequest === countsVersion ? { counts: data.counts } : {}), pages: { ...state.pages, [view]: { items, cursor: data.next_cursor, loading: false, error: "", version, valid: true } } };
    });
    if (view === "active") useHistoryStore.getState().setLectures(store.getState().pages.active.items.map(i => ({ id: i.id, title: i.title, createdAt: i.created_at })));
  } catch (error) {
    if (store.getState().pages[view].version !== version) return;
    store.setState(state => ({ pages: { ...state.pages, [view]: { ...state.pages[view], loading: false, error: libraryError(error) } } }));
  }
}
async function refreshPDFs() {
  const version = ++pdfVersion;
  try {
    const pdfs = await fetchPDFHistory();
    if (version === pdfVersion) useHistoryStore.getState().setPDFs(pdfs);
  } catch {
    if (version === pdfVersion) store.setState({ notice: "教材列表加载失败，请刷新重试。" });
  }
}
async function revalidate() {
  const selected = useHistoryStore.getState().currentLectureId;
  const readingRevision = LectureService.readingRevision();
  const metadata = ++metadataVersion;
  const stillSelected = () => metadata === metadataVersion && readingRevision === LectureService.readingRevision() && useHistoryStore.getState().currentLectureId === selected;
  await Promise.all([read(store.getState().view), refreshPDFs(), (async () => {
    if (!selected) return;
    try {
      await fetchLectureDetail(selected);
      // Detail keeps its historical contract. Locate authoritative management
      // metadata, even when the selected course is beyond the first page.
      for (const view of views.filter(v => v !== "trash")) {
        let cursor: string | undefined;
        do {
          if (!stillSelected()) return;
          const data = await fetchLectureLibrary(view, cursor);
          if (!stillSelected()) return;
          const found = data.items.find(item => item.id === selected);
          if (found) { store.setState(state => ({ entities: { ...state.entities, [selected]: found } })); return; }
          cursor = data.next_cursor || undefined;
        } while (cursor);
      }
    }
    catch (error) { if (is404(error) && stillSelected()) LectureService.clearSelection(selected, "课程已移入回收站或不可用"); }
  })()]);
}
const service = {
  refresh: read,
  loadMore: (view: LibraryView) => read(view, true),
  refreshPDFs,
  revalidate,
  async invalidate() {
    store.getState().invalidate(); ++pdfVersion; ++countsVersion; ++metadataVersion;
    await Promise.all([read(store.getState().view), refreshPDFs()]);
  },
  async mutate(item: LectureLibraryItem, action: LifecycleAction) {
    if (store.getState().pending[item.id]) return false;
    store.getState().invalidate(); ++pdfVersion; ++countsVersion; ++metadataVersion;
    store.setState(state => { const errors = { ...state.errors }; delete errors[item.id]; return { pending: { ...state.pending, [item.id]: true }, errors, notice: "" }; });
    try {
      const { lecture } = await changeLectureLifecycle(item.id, action, item.lifecycle_revision);
      store.getState().invalidate(); ++pdfVersion; ++countsVersion; ++metadataVersion;
      store.setState(state => ({ entities: { ...state.entities, [item.id]: lecture }, pages: Object.fromEntries(views.map(view => [view, { ...state.pages[view], items: state.pages[view].items.filter(i => i.id !== item.id) }])) as typeof state.pages, notice: { archive: "已归档，可在已归档中查看", unarchive: "已移回学习记录", trash: "已移入回收站，可恢复", restore: "已恢复到原分类" }[action] }));
      if (lecture.lifecycle === "trashed") LectureService.clearSelection(item.id);
      await Promise.all([read(store.getState().view), refreshPDFs()]);
      channel?.postMessage({ type: "lecture-library-invalidated" });
      return true;
    } catch (error) {
      store.setState(state => ({ errors: { ...state.errors, [item.id]: { message: libraryError(error), action } } }));
      // A conflict refreshes server facts. Retrying uses that revision, never an invented one.
      await Promise.all([read(store.getState().view), refreshPDFs()]);
      return false;
    } finally {
      store.setState(state => { const pending = { ...state.pending }; delete pending[item.id]; return { pending }; });
    }
  },
  startSync() {
    const focus = () => { void revalidate(); };
    window.addEventListener("focus", focus);
    if (typeof BroadcastChannel !== "undefined") {
      channel = new BroadcastChannel("professorai-lecture-library");
      channel.onmessage = () => { store.getState().invalidate(); void revalidate(); };
    }
    void revalidate();
    return () => { window.removeEventListener("focus", focus); channel?.close(); channel = undefined; };
  },
};
export default service;
