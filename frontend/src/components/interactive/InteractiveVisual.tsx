import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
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
  code: string;
}

function InteractiveVisualInner({
  code,
  meta,
}: {
  code: string;
  meta: VisualMetadata;
}) {
  const theme = useAppearanceStore((state) => state.theme);
  const [initialTheme] = useState(theme);
  const [canvasMode, setCanvasMode] = useState<CanvasMode>(meta.canvas);
  const [height, setHeight] = useState<number>(meta.initialHeight);
  const [modalHeight, setModalHeight] = useState<number>(
    Math.max(400, meta.initialHeight),
  );
  const [resetKey, setResetKey] = useState(0);
  const [showCode, setShowCode] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [runtimeError, setRuntimeError] = useState<string | null>(null);

  const rawId = useId();
  const inlineId = `viz-inline-${rawId}-${resetKey}`;
  const modalId = `viz-modal-${rawId}-${resetKey}`;
  const inlineIframeRef = useRef<HTMLIFrameElement>(null);
  const modalIframeRef = useRef<HTMLIFrameElement>(null);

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

  const modalDoc = useMemo(
    () =>
      expanded
        ? buildSandboxDocument(meta, {
            theme: initialTheme,
            canvasMode: meta.canvas,
            instanceId: modalId,
          })
        : "",
    [meta, initialTheme, modalId, expanded],
  );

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
    syncFrameTheme(modalIframeRef.current);
  }, [syncFrameTheme]);

  useEffect(() => {
    function handleMessage(event: MessageEvent) {
      const payload = event.data;
      if (!payload || typeof payload !== "object") return;

      const fromInline =
        inlineIframeRef.current?.contentWindow != null &&
        event.source === inlineIframeRef.current.contentWindow &&
        payload.id === inlineId;
      const fromModal =
        modalIframeRef.current?.contentWindow != null &&
        event.source === modalIframeRef.current.contentWindow &&
        payload.id === modalId;

      if (!fromInline && !fromModal) return;

      if (payload.type === "professor-viz-resize") {
        const nextHeight = Number(payload.height);
        if (!Number.isFinite(nextHeight)) return;
        if (fromInline) {
          setHeight(Math.min(760, Math.max(120, Math.ceil(nextHeight))));
        } else if (fromModal) {
          setModalHeight(Math.min(780, Math.max(240, Math.ceil(nextHeight))));
        }
      } else if (payload.type === "professor-viz-error") {
        setRuntimeError(
          typeof payload.message === "string" && payload.message.trim()
            ? payload.message.trim()
            : "交互图解脚本执行异常",
        );
      }
    }

    window.addEventListener("message", handleMessage);
    return () => window.removeEventListener("message", handleMessage);
  }, [inlineId, modalId]);

  useEffect(() => {
    if (!expanded) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setExpanded(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [expanded]);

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
              setResetKey((prev) => prev + 1);
            }}
          >
            <RotateCcw size={13} />
          </button>
          <button
            type="button"
            className="interactiveMiniBtn"
            aria-label="放大查看图解"
            title="放大查看图解"
            onClick={() => setExpanded(true)}
          >
            <Maximize2 size={13} />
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

      {expanded &&
        createPortal(
          <div
            className="interactiveModalBackdrop"
            role="dialog"
            aria-modal="true"
            aria-label={meta.title}
            onClick={(event) => {
              if (event.target === event.currentTarget) setExpanded(false);
            }}
          >
            <div
              className={`interactiveModalPanel${canvasMode === "dark" ? " isDarkStage" : ""}`}
            >
              <div className="interactiveModalHeader">
                <div className="interactiveModalHeading">
                  <span className="interactiveBadge">
                    <SlidersHorizontal size={13} />
                    <span>交互图解</span>
                  </span>
                  <h4>{meta.title}</h4>
                </div>
                <div className="interactiveHeaderControls">
                  <button
                    type="button"
                    className="interactiveMiniBtn"
                    aria-label={
                      canvasMode === "dark" ? "切换浅色画布" : "切换深色画布"
                    }
                    onClick={() =>
                      setCanvasMode((prev) =>
                        prev === "dark" ? "theme" : "dark",
                      )
                    }
                  >
                    {canvasMode === "dark" ? <Sun size={14} /> : <Moon size={14} />}
                  </button>
                  <button
                    type="button"
                    className="interactiveMiniBtn"
                    aria-label="重置放大视图"
                    onClick={() => {
                      setRuntimeError(null);
                      setResetKey((prev) => prev + 1);
                    }}
                  >
                    <RotateCcw size={13} />
                  </button>
                  <button
                    type="button"
                    className="interactiveMiniBtn"
                    aria-label="关闭放大视图"
                    onClick={() => setExpanded(false)}
                  >
                    <X size={15} />
                  </button>
                </div>
              </div>
              <div className="interactiveModalBody">
                <iframe
                  key={modalId}
                  ref={modalIframeRef}
                  className="interactiveSandboxFrame"
                  title={`${meta.title}（放大视图）`}
                  sandbox="allow-scripts"
                  referrerPolicy="no-referrer"
                  srcDoc={modalDoc}
                  onLoad={() => syncFrameTheme(modalIframeRef.current)}
                  style={{ height: `${modalHeight}px` }}
                />
              </div>
            </div>
          </div>,
          document.body,
        )}
    </div>
  );
}

export default function InteractiveVisual({ code }: Props) {
  const meta = useMemo(() => parseVisualMetadata(code), [code]);
  return <InteractiveVisualInner key={code} code={code} meta={meta} />;
}
