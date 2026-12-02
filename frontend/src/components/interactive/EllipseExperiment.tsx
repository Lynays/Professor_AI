import { useState } from "react";
import { ellipse, type Selection, type VisualBlock } from "./visualContext";
import ReferenceButton from "./ReferenceButton";

export default function EllipseExperiment({ block }: { block?: VisualBlock }) {
  const [selection, setSelection] = useState<Selection>({ mode: "slider", x: 3.5 });
  const { x, y, area, summary } = ellipse(selection);
  return <section className="interactiveCard" data-interactive-type="experiment">
    <h4 className="interactiveTitle">椭圆内接矩形</h4>
    <p>矩形越来越宽，面积一定越来越大吗？</p>
    <div className="ellipseLab">
      <svg viewBox="-4.6 -2.5 9.2 5" role="img" aria-label={`椭圆与内接矩形，半宽 ${x.toFixed(3)}，半高 ${y.toFixed(3)}`}>
        <path d="M-4.5 0h9 M0 -2.4v4.8" stroke="var(--ic-track)" strokeWidth=".035"/>
        <ellipse rx="4" ry="2" fill="none" stroke="currentColor" strokeWidth=".045"/>
        <rect x={-x} y={-y} width={2*x} height={2*y} fill="var(--ic-accent)" fillOpacity=".17" stroke="var(--ic-accent)" strokeWidth=".055"/>
      </svg>
      <div>
        <label>半宽 x <input type="range" min=".20" max="3.95" step=".01" value={x} aria-valuetext={x.toFixed(3)}
          onChange={e => setSelection({mode: "slider", x: e.target.valueAsNumber})}/></label>
        <dl>{[["半宽 x", x], ["半高 y", y], ["面积 A", area]].map(([label, value]) =>
          <div key={label}><dt>{label}</dt><dd>{Number(value).toFixed(3)}</dd></div>)}</dl>
        <button type="button" className="interactiveActionBtn" onClick={() => setSelection({mode: "maximum"})}>定位最大面积</button>
        <button type="button" className="interactiveActionBtn" onClick={() => setSelection({mode: "slider", x: 3.5})}>重置</button>
      </div>
    </div>
    <p>先把半宽拖到两端，再找面积由增转减的位置。</p>
    <ReferenceButton block={block} reference={block ? {sectionId: block.section_id, summary,
      context: {version: 1, kind: "template", source: block.source, template: "ellipse-rectangle-v1", selection}} : null}/>
  </section>;
}
