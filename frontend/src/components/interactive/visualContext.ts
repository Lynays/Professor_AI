import { createContext } from "react";
import limits from "../../../../shared/visual-state-limits.json";

export type Source = { kind: "lecture"; block_id: string }
  | { kind: "assistant"; chat_id: number; block_id: string };
export type Selection = { mode: "maximum" } | { mode: "slider"; x: number };
type Scalar = string | number | boolean;
type Readings = Record<string, Scalar | Scalar[]>;
export interface SandboxState { summary: string; params: Readings; metrics: Readings }
export type VisualContext = { version: 1; source: Source } & (
  { kind: "template"; template: "ellipse-rectangle-v1"; selection: Selection }
  | { kind: "sandbox_state"; state: SandboxState }
);
export interface VisualBlock {
  source: Source;
  section_id: number | null;
  start_line: number;
  end_line: number;
  kind: "block" | "visual";
  template: string | null;
}
export interface Reference {
  context: VisualContext;
  sectionId: number | null;
  summary: string;
}

export const VisualManifest = createContext<VisualBlock[]>([]);
export const CiteVisual = createContext<((reference: Reference) => void) | null>(null);

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && Object.prototype.toString.call(value) === "[object Object]";
}
function short(value: unknown, length: number): value is string {
  return typeof value === "string" && value.length <= 2 * length && [...value].length <= length;
}
function scalar(value: unknown) {
  return typeof value === "boolean" || Number.isFinite(value) || short(value, limits.text);
}
function readings(value: unknown): boolean {
  if (!record(value) || Object.keys(value).length > limits.fields) return false;
  return Object.entries(value).every(([key, item]) => key && short(key, limits.key)
    && (Array.isArray(item) ? item.length <= limits.array && Array.from(item).every(scalar) : scalar(item)));
}
export function validFrame(value: unknown): value is SandboxState {
  if (!record(value) || Object.keys(value).length !== 3 ||
      !short(value.summary, limits.summary) || !value.summary.trim() ||
      !readings(value.params) || !readings(value.metrics)) return false;
  return new TextEncoder().encode(JSON.stringify(value)).length <= limits.bytes;
}

export function ellipse(selection: Selection) {
  const maximum = selection.mode === "maximum";
  const x = maximum ? 2 * Math.SQRT2 : selection.x;
  const y = maximum ? Math.SQRT2 : 2 * Math.sqrt(1 - x * x / 16);
  const area = maximum ? 16 : 4 * x * y;
  const action = maximum ? "已定位最大值" : `手动半宽 ${x.toFixed(3)}`;
  return { x, y, area, summary: `椭圆内接矩形 · ${action} · 面积 ${area.toFixed(3)}` };
}
