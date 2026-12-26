import { memo } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import { createInteractiveMarkdownComponents } from "../interactive/markdownComponents";
import { VisualManifest } from "../interactive/visualContext";
import type { SavedVisual } from "../../api/chat";
import type { ChatMessage } from "../../store/chatStore";

const components = createInteractiveMarkdownComponents();

function Readings({ values }: { values: Record<string, unknown> }) {
  return (
    <dl>
      {Object.entries(values).map(([key, value]) => (
        <div key={key}>
          <dt>{key}</dt>
          <dd>
            {Array.isArray(value)
              ? "[" + value.map((v) => JSON.stringify(v)).join(", ") + "]"
              : String(value)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function VisualReadings({ snapshot }: { snapshot?: SavedVisual }) {
  if (snapshot?.kind === "sandbox_state" && snapshot.state) {
    return (
      <details>
        <summary>查看当时读数</summary>
        <strong>图界面上报</strong>
        <p>参数</p>
        <Readings values={snapshot.state.params} />
        <p>指标</p>
        <Readings values={snapshot.state.metrics} />
      </details>
    );
  }
  if (snapshot?.kind === "template" && snapshot.metrics && snapshot.selection) {
    return (
      <details>
        <summary>查看当时读数</summary>
        <strong>模板已复算</strong>
        <p>
          {snapshot.selection.mode === "maximum"
            ? "定位最大面积"
            : `手动半宽 ${snapshot.selection.x}`}
        </p>
        <Readings
          values={{
            "半宽 x": snapshot.metrics.x,
            "半高 y": snapshot.metrics.y,
            "面积 A": snapshot.metrics.area,
          }}
        />
      </details>
    );
  }
  return null;
}

export default memo(function ChatBubble({
  role,
  content,
  blocks,
  summary,
  snapshot,
}: ChatMessage) {
  const assistant = role === "assistant";
  return (
    <div className={assistant ? "messageRow aiRow" : "messageRow userRow"}>
      <div className={assistant ? "bubble aiBubble" : "bubble userBubble"}>
        {assistant && <div className="aiBubbleLabel">Professor AI · 助教解析</div>}
        {summary && (
          <blockquote className="visualQuote">
            {summary}
            <VisualReadings snapshot={snapshot} />
          </blockquote>
        )}
        <VisualManifest.Provider value={blocks ?? []}>
          <ReactMarkdown
            remarkPlugins={[remarkGfm, remarkMath]}
            rehypePlugins={[rehypeKatex]}
            components={assistant ? components : undefined}
          >
            {content}
          </ReactMarkdown>
        </VisualManifest.Provider>
      </div>
    </div>
  );
});
