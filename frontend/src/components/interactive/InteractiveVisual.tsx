import { useCallback, useEffect, useLayoutEffect, useId, useMemo, useRef, useState } from "react";
import ReferenceButton from "./ReferenceButton";
import { validFrame, type SandboxState, type VisualBlock } from "./visualContext";
import {
  AlertTriangle,
  Code2,
  Maximize2,
  Moon,
  RotateCcw,
  SlidersHorizontal,
  Sun,
  X,
} from "lucide-react";
import { useAppearanceStore } from "../../store/appearanceStore";
import {
  buildSandboxDocument,
  parseVisualMetadata,
  resolveSandboxMode,
  type CanvasMode,
  type VisualMetadata,
} from "./sandbox";

interface Props {
  block?: VisualBlock;
  code: string;
}

function InteractiveVisualInner({
  code,
  meta, block,
}: Props & {
  meta: VisualMetadata;
}) {
  const theme = useAppearanceStore((state) => state.theme);
  const [initialTheme] = useState(theme);
  const [canvasMode, setCanvasMode] = useState<CanvasMode>(meta.canvas);
  const [height, setHeight] = useState<number>(meta.initialHeight);
  const [resetKey, setResetKey] = useState(0);
  const [showCode, setShowCode] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [runtimeError, setRuntimeError] = useState<string | null>(null);

  const rawId = useId();
  const inlineId = `viz-inline-${rawId}-${resetKey}`;
  const card = useRef<HTMLDivElement>(null);
  const expandButton = useRef<HTMLButtonElement>(null);
  const sequence = useRef(0);
  const [frame, setFrame] = useState<SandboxState | null>(null);
  const inlineIframeRef = useRef<HTMLIFrameElement>(null);


  const currentMode = resolveSandboxMode(theme, canvasMode);

  // Build srcDoc from initial mount mode so live theme/canvas switches never reset slider state.
  const inlineDoc = useMemo(
    () =>
      buildSandboxDocument(meta, {
        theme: initialTheme,
        canvasMode: meta.canvas,
        instanceId: inlineId,
      }),
    [meta, initialTheme, inlineId],
  );

  const close = useCallback((restoreFocus = true) => {
    if (!card.current?.hasAttribute("data-expanded")) return;
    card.current.hidePopover?.();
    card.current.removeAttribute("popover");
    setExpanded(false);
    if (restoreFocus) expandButton.current?.focus();
  }, []);

  function enlarge() {
    if (card.current?.showPopover) {
      card.current.setAttribute("popover", "manual");
      card.current.showPopover();
    }
    setExpanded(true);
    expandButton.current?.focus();
  }

  const syncFrameTheme = useCallback(
    (iframe: HTMLIFrameElement | null) => {
      iframe?.contentWindow?.postMessage(
        { type: "professor-viz-theme", mode: currentMode },
        "*",
      );
    },
    [currentMode],
  );

  useEffect(() => {
    syncFrameTheme(inlineIframeRef.current);
  }, [syncFrameTheme]);

  useLayoutEffect(() => {
    function handleMessage(event: MessageEvent) {
      const payload = event.data;
      if (!payload || typeof payload !== "object") return;

      const fromInline =
        inlineIframeRef.current?.contentWindow != null &&
        event.source === inlineIframeRef.current.contentWindow &&
        payload.id === inlineId;
      if (!fromInline) return;
      if (payload.type === "professor-viz-state") {
        if (!Number.isSafeInteger(payload.seq) || payload.seq <= sequence.current) return;
        sequence.current = payload.seq;
        setFrame(validFrame(payload.state) ? payload.state : null);
      } else if (payload.type === "professor-viz-close") {
        close();
      } else if (payload.type === "professor-viz-resize") {
        const nextHeight = Number(payload.height);
        if (Number.isFinite(nextHeight)) setHeight(Math.min(760, Math.max(120, Math.ceil(nextHeight))));
      } else if (payload.type === "professor-viz-error") {
        setFrame(null);
        setRuntimeError(
          typeof payload.message === "string" && payload.message.trim()
            ? payload.message.trim()
            : "交互图解脚本执行异常",
        );
      }
    }

    window.addEventListener("message", handleMessage);
    return () => window.removeEventListener("message", handleMessage);
  }, [inlineId, close]);

  useEffect(() => {
    if (!expanded) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") close();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [expanded, close]);

  if (!meta.bodyHtml.trim()) {
    return (
      <div className="interactiveCard interactiveFallbackCard">
        <div className="interactiveCardHeader">
          <span className="interactiveBadge">
            <SlidersHorizontal size={13} />
            <span>交互图解</span>
          </span>
          <span className="interactiveFallbackMsg">该图解内容为空</span>
        </div>
      </div>
    );
  }

  return (
    <div
      className={`interactiveCard interactiveVisualCard${canvasMode === "dark" ? " isDarkStage" : ""}`}
      ref={card}
      role={expanded ? "dialog" : undefined}
      aria-label={expanded ? meta.title : undefined}
      data-expanded={expanded || undefined}
      data-interactive-type="visual"
      data-canvas-mode={canvasMode}
    >
      <div className="interactiveCardHeader">
        <span className="interactiveBadge">
          <SlidersHorizontal size={13} />
          <span>交互图解</span>
        </span>
        <h4 className="interactiveTitle">{meta.title}</h4>
        <div className="interactiveHeaderControls">
          <button
            type="button"
            className="interactiveMiniBtn"
            aria-label={canvasMode === "dark" ? "切换浅色画布" : "切换深色画布"}
            title={canvasMode === "dark" ? "切换浅色画布" : "切换深色画布"}
            onClick={() =>
              setCanvasMode((prev) => (prev === "dark" ? "theme" : "dark"))
            }
          >
            {canvasMode === "dark" ? <Sun size={14} /> : <Moon size={14} />}
          </button>
          <button
            type="button"
            className="interactiveMiniBtn"
            aria-label="重置交互状态"
            title="重置交互状态"
            onClick={() => {
              setRuntimeError(null);
              setFrame(null);
              sequence.current = 0;
              setResetKey((prev) => prev + 1);
            }}
          >
            <RotateCcw size={13} />
          </button>
          <button
            type="button"
            className="interactiveMiniBtn"
            ref={expandButton}
            aria-label={expanded ? "关闭放大视图" : "放大查看图解"}
            title={expanded ? "关闭放大视图" : "放大查看图解"}
            onClick={() => expanded ? close() : enlarge()}
          >
            {expanded ? <X size={15} /> : <Maximize2 size={13} />}
          </button>
          <button
            type="button"
            className={`interactiveMiniBtn${showCode ? " isActive" : ""}`}
            aria-label={showCode ? "隐藏图解源码" : "查看图解源码"}
            aria-pressed={showCode}
            title={showCode ? "隐藏图解源码" : "查看图解源码"}
            onClick={() => setShowCode((prev) => !prev)}
          >
            <Code2 size={14} />
          </button>
        </div>
      </div>

      {runtimeError && (
        <div className="interactiveErrorBanner" role="alert">
          <AlertTriangle size={14} />
          <span>图解脚本出现异常：{runtimeError}</span>
        </div>
      )}

      <div className="interactiveIframeWrap">
        <iframe
          key={inlineId}
          ref={inlineIframeRef}
          className="interactiveSandboxFrame"
          title={meta.title}
          sandbox="allow-scripts"
          referrerPolicy="no-referrer"
          loading="lazy"
          srcDoc={inlineDoc}
          onLoad={() => syncFrameTheme(inlineIframeRef.current)}
          style={{ height: `${height}px` }}
        />
      </div>

      {showCode && (
        <pre className="interactiveRawPre">
          <code>{code}</code>
        </pre>
      )}

      <ReferenceButton block={block} beforeCite={() => close(false)}
        reference={block && frame && !runtimeError ? {sectionId: block.section_id, summary: frame.summary,
          context: {version: 1, kind: "sandbox_state", source: block.source, state: frame}} : null}/>
    </div>
  );
}

export default function InteractiveVisual({ code, block }: Props) {
  const meta = useMemo(() => parseVisualMetadata(code), [code]);
  return <InteractiveVisualInner key={code} code={code} meta={meta} block={block} />;
}
