import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";
import PDFToolbar from "./PDFToolbar";
import { usePDFStore } from "../../store/pdfStore";
pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();
function PDFDocument({ file }: { file: string }) {
  const page = usePDFStore((state) => state.currentPage);
  const setPage = usePDFStore((state) => state.setPage);
  const [pages, setPages] = useState(0);
  const [width, setWidth] = useState(280);
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!container.current) return;
    const observer = new ResizeObserver((entries) =>
      setWidth(Math.max(100, Math.floor(entries[0].contentRect.width))),
    );
    observer.observe(container.current);
    return () => observer.disconnect();
  }, []);
  return (
    <>
      <div className="pdfControls">
        <button
          className="iconButton"
          aria-label="PDF 上一页"
          disabled={page <= 1}
          onClick={() => setPage(page - 1)}
        >
          <ChevronLeft size={18} />
        </button>
        <span className="muted">
          {page} / {pages || "…"}
        </span>
        <button
          className="iconButton"
          aria-label="PDF 下一页"
          disabled={!pages || page >= pages}
          onClick={() => setPage(page + 1)}
        >
          <ChevronRight size={18} />
        </button>
        <button
          className="iconButton pdfClose"
          aria-label="关闭 PDF"
          onClick={() => usePDFStore.getState().close()}
        >
          <X size={17} />
        </button>
      </div>
      <div className="pdfContent" ref={container}>
        <Document
          file={file}
          loading={<p className="inlineStatus">正在打开教材…</p>}
          error={
            <p className="notice error" role="alert">
              PDF 加载失败，请检查文件是否存在。
            </p>
          }
          onLoadSuccess={(pdf) => {
            setPages(pdf.numPages);
            if (page > pdf.numPages) setPage(pdf.numPages);
          }}
        >
          <Page
            pageNumber={Math.min(page, pages || 1)}
            width={width}
            loading="正在渲染页面…"
            error="此页渲染失败"
          />
        </Document>
      </div>
    </>
  );
}
export default function PDFViewer({ embedded = false }: { embedded?: boolean }) {
  const file = usePDFStore((state) => state.currentPDF);
  const content = (
    <>
      <PDFToolbar />
      {file ? (
        <PDFDocument key={file} file={file} />
      ) : (
        <p className="muted" style={{ padding: "16px" }}>尚未上传 PDF。</p>
      )}
    </>
  );
  if (embedded) return content;
  return (
    <section className="pdfContainer" aria-label="PDF 教材预览">
      {content}
    </section>
  );
}
