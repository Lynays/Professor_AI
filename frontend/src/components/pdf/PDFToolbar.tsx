import { FileText } from "lucide-react";
import { usePDFStore } from "../../store/pdfStore";
export default function PDFToolbar() {
  const name = usePDFStore((state) => state.filename);
  return (
    <header className="pdfToolbar">
      <div className="pdfToolbarLeft">
        <FileText size={17} />
        <span className="pdfFileName" title={name}>
          {name || "课程教材"}
        </span>
      </div>
    </header>
  );
}
