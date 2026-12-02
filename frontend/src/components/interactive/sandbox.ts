import type { Appearance } from "../../store/appearanceStore";

export type CanvasMode = "theme" | "dark";

export interface VisualMetadata {
  title: string;
  canvas: CanvasMode;
  initialHeight: number;
  bodyHtml: string;
  extraStyles: string;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function parseVisualMetadata(rawCode: string): VisualMetadata {
  let code = rawCode.replace(/^\uFEFF/, "").trim();
  let title = "";
  let canvas: CanvasMode = "theme";
  let initialHeight = 320;

  const metaMatch = code.match(/^<!--\s*([\s\S]*?)\s*-->/);
  if (metaMatch) {
    const content = metaMatch[1];
    const parts = content.split("|");
    let matchedMeta = false;
    for (const part of parts) {
      const idx = part.indexOf(":");
      if (idx <= 0) continue;
      const key = part.slice(0, idx).trim().toLowerCase();
      const val = part.slice(idx + 1).trim();
      if (!val) continue;
      if (key === "title") {
        title = val;
        matchedMeta = true;
      } else if (key === "canvas" || key === "theme") {
        canvas = val.toLowerCase() === "dark" ? "dark" : "theme";
        matchedMeta = true;
      } else if (key === "height") {
        const parsed = Number(val);
        if (Number.isFinite(parsed)) {
          initialHeight = clamp(Math.round(parsed), 140, 720);
          matchedMeta = true;
        }
      }
    }
    if (matchedMeta) {
      code = code.slice(metaMatch[0].length).trim();
    }
  }

  let extraStyles = "";
  let bodyHtml = code;

  // If the LLM produced a full HTML document, extract <style> tags and <body> content safely.
  if (/<html[\s>]/i.test(code) || /<!doctype\s+html/i.test(code)) {
    const titleTag = code.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
    if (!title && titleTag) {
      title = titleTag[1].trim();
    }
    const headMatch = code.match(/<head[^>]*>([\s\S]*?)<\/head>/i);
    if (headMatch) {
      const styles = headMatch[1].match(/<style[\s\S]*?<\/style>/gi);
      if (styles) extraStyles = styles.join("\n");
    }
    const bodyMatch = code.match(/<body[^>]*>([\s\S]*?)<\/body>/i);
    if (bodyMatch) {
      bodyHtml = bodyMatch[1].trim();
    }
  }

  if (!title) {
    const headingMatch = bodyHtml.match(/<h[1-4][^>]*>([^<]{2,60})<\/h[1-4]>/i);
    if (headingMatch) {
      title = headingMatch[1].trim();
    }
  }

  return {
    title: title || "交互图解",
    canvas,
    initialHeight,
    bodyHtml,
    extraStyles,
  };
}

export function resolveSandboxMode(
  theme: Appearance,
  canvasMode: CanvasMode,
): "dark" | "classic" | "scholar" {
  return canvasMode === "dark" ? "dark" : theme;
}

const SANDBOX_BASE_CSS = `
:root,
html[data-mode="classic"] {
  --viz-bg: #faf8fd;
  --viz-surface: #ffffff;
  --viz-surface-2: #f1ecf8;
  --viz-ink: #2f283d;
  --viz-muted: #6f6680;
  --viz-accent: #0f9d8a;
  --viz-accent-strong: #0b7c6d;
  --viz-accent-soft: rgba(15, 157, 138, 0.16);
  --viz-secondary: #79539b;
  --viz-axis: rgba(66, 56, 86, 0.56);
  --viz-grid: rgba(118, 89, 143, 0.13);
  --viz-line: rgba(118, 89, 143, 0.22);
  --viz-track: rgba(118, 89, 143, 0.16);
  --viz-thumb: #ffffff;
  --viz-thumb-ring: rgba(15, 157, 138, 0.4);
  --viz-font: Inter, -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
  --viz-mono: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  color-scheme: light;
}
html[data-mode="scholar"] {
  --viz-bg: #f8f6ee;
  --viz-surface: #fdfbf6;
  --viz-surface-2: #eeefe4;
  --viz-ink: #2f3731;
  --viz-muted: #646e61;
  --viz-accent: #1f826d;
  --viz-accent-strong: #176655;
  --viz-accent-soft: rgba(31, 130, 109, 0.16);
  --viz-secondary: #476353;
  --viz-axis: rgba(52, 61, 54, 0.54);
  --viz-grid: rgba(128, 122, 92, 0.15);
  --viz-line: rgba(144, 124, 82, 0.24);
  --viz-track: rgba(100, 110, 92, 0.18);
  --viz-thumb: #fffdf8;
  --viz-thumb-ring: rgba(31, 130, 109, 0.36);
  --viz-font: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
  --viz-mono: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  color-scheme: light;
}
html[data-mode="dark"] {
  --viz-bg: #2f3134;
  --viz-surface: #393c40;
  --viz-surface-2: #43474c;
  --viz-ink: #f2f4f7;
  --viz-muted: #b5bcc4;
  --viz-accent: #18b89c;
  --viz-accent-strong: #2ad0b3;
  --viz-accent-soft: rgba(24, 184, 156, 0.22);
  --viz-secondary: #8fb4ff;
  --viz-axis: rgba(240, 244, 248, 0.72);
  --viz-grid: rgba(255, 255, 255, 0.12);
  --viz-line: rgba(255, 255, 255, 0.17);
  --viz-track: rgba(255, 255, 255, 0.15);
  --viz-thumb: #ffffff;
  --viz-thumb-ring: rgba(24, 184, 156, 0.45);
  --viz-font: Inter, -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
  --viz-mono: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  color-scheme: dark;
}
*, *::before, *::after {
  box-sizing: border-box;
}
html, body {
  margin: 0;
  padding: 0;
  background: var(--viz-bg);
  color: var(--viz-ink);
  font-family: var(--viz-font);
  font-size: 14px;
  line-height: 1.55;
  overflow-x: hidden;
  -webkit-font-smoothing: antialiased;
}
body {
  padding: 16px 18px 18px;
}
svg {
  max-width: 100%;
  height: auto;
  display: block;
}
canvas {
  max-width: 100%;
  display: block;
}
.viz-root {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.viz-stage {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}
.viz-controls {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.viz-control-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
  color: var(--viz-muted);
}
.viz-control-row strong {
  color: var(--viz-ink);
  font-variant-numeric: tabular-nums;
}
input[type="range"] {
  -webkit-appearance: none;
  appearance: none;
  width: 100%;
  height: 18px;
  border-radius: 999px;
  background: var(--viz-track);
  outline: none;
  cursor: pointer;
  padding: 0 3px;
}
input[type="range"]::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--viz-thumb);
  border: 2px solid var(--viz-accent);
  box-shadow: 0 1px 6px rgba(0, 0, 0, 0.22);
  transition: transform 0.14s ease, box-shadow 0.14s ease;
}
input[type="range"]::-webkit-slider-thumb:hover {
  transform: scale(1.1);
  box-shadow: 0 0 0 4px var(--viz-thumb-ring);
}
input[type="range"]::-moz-range-thumb {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--viz-thumb);
  border: 2px solid var(--viz-accent);
  box-shadow: 0 1px 6px rgba(0, 0, 0, 0.22);
}
.viz-metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
  gap: 12px;
  padding-top: 2px;
}
.viz-metric {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.viz-metric-label {
  font-size: 12px;
  color: var(--viz-muted);
}
.viz-metric-value {
  font-size: 23px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--viz-ink);
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}
.viz-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.viz-btn,
button {
  flex: 1 1 auto;
  min-height: 38px;
  padding: 8px 14px;
  border-radius: 999px;
  border: 1px solid var(--viz-line);
  background: var(--viz-surface);
  color: var(--viz-ink);
  font: inherit;
  font-size: 13px;
  font-weight: 550;
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}
.viz-btn:hover,
button:hover {
  border-color: var(--viz-accent);
  color: var(--viz-accent);
  background: var(--viz-surface-2);
}
.viz-btn.is-active {
  background: var(--viz-accent-soft);
  border-color: var(--viz-accent);
  color: var(--viz-accent);
}
.viz-caption {
  margin: 0;
  font-size: 12.5px;
  color: var(--viz-muted);
  line-height: 1.6;
}
@media (max-width: 360px) {
  body {
    padding: 12px 12px 14px;
  }
  .viz-metric-value {
    font-size: 19px;
  }
}
`;

export function buildSandboxDocument(
  meta: VisualMetadata,
  options: { theme: Appearance; canvasMode: CanvasMode; instanceId: string },
): string {
  const mode = resolveSandboxMode(options.theme, options.canvasMode);
  const safeId = JSON.stringify(options.instanceId);
  const bridgeScript = `
(function () {
  var ID = ${safeId};
  var lastHeight = 0;
  function measure() {
    var root = document.body;
    if (!root) return;
    var height = Math.ceil(Math.max(root.scrollHeight, root.getBoundingClientRect().height));
    if (height > 0 && Math.abs(height - lastHeight) >= 2) {
      lastHeight = height;
      window.parent.postMessage({ type: "professor-viz-resize", id: ID, height: height }, "*");
    }
  }
  function schedule() {
    window.requestAnimationFrame(measure);
  }
  var sequence = 0;
  window.addEventListener("keydown", function (event) {
    if (event.key === "Escape") window.parent.postMessage({type: "professor-viz-close", id: ID}, "*");
  }, true);
  window.ProfessorViz = {
    reportState: function (state) {
      var message = {type: "professor-viz-state", id: ID, seq: ++sequence, state: state};
      try { window.parent.postMessage(message, "*"); }
      catch { message.state = null; window.parent.postMessage(message, "*"); }
    },
    notifyResize: schedule,
    fmt: function (value, digits) {
      var num = Number(value);
      return Number.isFinite(num) ? num.toFixed(digits == null ? 3 : digits) : "--";
    }
  };
  window.addEventListener("message", function (event) {
    if (event.source !== window.parent || !event.data || event.data.type !== "professor-viz-theme") return;
    if (event.data.mode) {
      document.documentElement.dataset.mode = event.data.mode;
    }
  });
  window.addEventListener("error", function (event) {
    var msg = (event && event.message) ? String(event.message) : "脚本执行异常";
    window.parent.postMessage({ type: "professor-viz-error", id: ID, message: msg }, "*");
  });
  window.addEventListener("unhandledrejection", function (event) {
    var reason = event && event.reason ? String(event.reason) : "异步计算异常";
    window.parent.postMessage({ type: "professor-viz-error", id: ID, message: reason }, "*");
  });
  if (typeof ResizeObserver !== "undefined") {
    var observer = new ResizeObserver(schedule);
    if (document.body) observer.observe(document.body);
  }
  window.addEventListener("load", function () {
    schedule();
    window.setTimeout(measure, 120);
  });
  window.setTimeout(measure, 40);
})();
`;

  return `<!DOCTYPE html>
<html lang="zh-CN" data-mode="${mode}">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:;" />
<style>${SANDBOX_BASE_CSS}</style>
${meta.extraStyles}
</head>
<body>
<script>${bridgeScript}</script>
${meta.bodyHtml}
</body>
</html>`;
}
