import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import type { LectureLibraryItem } from "../../api/lectureLibrary";
export default function DeleteLectureDialog({ lecture, close, confirm }: { lecture: LectureLibraryItem; close: () => void; confirm: () => void }) {
  const dialog = useRef<HTMLDivElement>(null);
  useEffect(() => { dialog.current?.querySelector<HTMLButtonElement>("button")?.focus(); }, []);
  return createPortal(
    <div className="lectureDialogBackdrop" onPointerDown={event => { if (event.target === event.currentTarget) close(); }}>
      <div ref={dialog} role="dialog" aria-modal="true" aria-labelledby="deleteLectureTitle" aria-describedby="deleteLectureDescription" className="lectureDeleteDialog"
        onKeyDown={event => {
          if (event.key === "Escape") { event.preventDefault(); close(); }
          if (event.key === "Tab") {
            const buttons = Array.from(dialog.current!.querySelectorAll<HTMLButtonElement>("button"));
            const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
            event.preventDefault(); buttons[(index + (event.shiftKey ? -1 : 1) + buttons.length) % buttons.length].focus();
          }
        }}>
        <h2 id="deleteLectureTitle">删除课程会话</h2>
        <p className="lectureDeleteTitle">{lecture.title}</p>
        <p id="deleteLectureDescription">课程会移入回收站，可随时恢复。讲义、问答、练习及教材文件仍保留，本操作不会释放磁盘空间。既有全局学习画像不会自动回退。</p>
        <div className="lectureDialogActions">
          <button type="button" className="navButton" onClick={close}>取消</button>
          <button type="button" className="lectureDangerButton" onClick={confirm}>移入回收站</button>
        </div>
      </div>
    </div>, document.body);
}
