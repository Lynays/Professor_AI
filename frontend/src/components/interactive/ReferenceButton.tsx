import { useContext } from "react";
import { CiteVisual, type Reference, type VisualBlock } from "./visualContext";
import LectureService from "../../services/lectureService";

export default function ReferenceButton({ block, reference, beforeCite }: {
  block?: VisualBlock;
  reference: Reference | null;
  beforeCite?: () => void;
}) {
  const cite = useContext(CiteVisual);
  if (!cite) return null;
  if (!block) return <button type="button" className="interactiveActionBtn"
    onClick={() => void LectureService.refreshVisuals()}>刷新课程以定位此图</button>;
  return <button type="button" className="interactiveActionBtn" disabled={!reference}
    onClick={() => {
      if (!reference) return;
      beforeCite?.();
      cite(structuredClone(reference));
    }}>解释当前结果</button>;
}
