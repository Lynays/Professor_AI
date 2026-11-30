export interface FlowStep {
  label: string;
  badge?: string;
  detail?: string;
}

export interface FlowBlockData {
  type: "flow";
  title?: string;
  caption?: string;
  steps: FlowStep[];
}

export interface BarItem {
  label: string;
  level?: string;
  value: number;
  description?: string;
  detail?: string;
}

export interface BarsBlockData {
  type: "bars";
  title?: string;
  caption?: string;
  items: BarItem[];
}

export interface CompareGroupItem {
  label: string;
  detail?: string;
}

export interface CompareGroup {
  title: string;
  subtitle?: string;
  items: CompareGroupItem[];
  shared?: string;
  sharedDetail?: string;
}

export interface CompareTab {
  label: string;
  summary?: string;
  points: string[];
  example?: string;
}

export interface CompareBlockData {
  type: "compare";
  title?: string;
  caption?: string;
  groups?: CompareGroup[];
  tabs?: CompareTab[];
}

export interface StepperStep {
  title: string;
  highlight?: string;
  content: string;
}

export interface StepperBlockData {
  type: "stepper";
  title?: string;
  caption?: string;
  steps: StepperStep[];
}

export interface QuizBlockData {
  type: "quiz";
  title?: string;
  question: string;
  options: string[];
  answer: number;
  explanation?: string;
}

export type InteractiveBlockData =
  | FlowBlockData
  | BarsBlockData
  | CompareBlockData
  | StepperBlockData
  | QuizBlockData;

export type ParseBlockResult =
  | { ok: true; data: InteractiveBlockData }
  | { ok: false; error: string };

function asString(value: unknown): string {
  if (typeof value === "string") return value.trim();
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return "";
}

function asOptionalString(value: unknown): string | undefined {
  const text = asString(value);
  return text ? text : undefined;
}

function clamp(num: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, num));
}

function sanitizeJsonText(raw: string): string {
  const cleaned = raw
    .replace(/^\uFEFF/, "")
    .trim()
    .replace(/,\s*([}\]])/g, "$1");

  // Repair unescaped backslashes inside JSON strings (common in LLM LaTeX like "\lambda").
  let result = "";
  let inString = false;
  let i = 0;
  while (i < cleaned.length) {
    const ch = cleaned[i];
    if (!inString) {
      if (ch === '"') inString = true;
      result += ch;
      i += 1;
      continue;
    }
    if (ch === '"') {
      inString = false;
      result += ch;
      i += 1;
      continue;
    }
    if (ch === "\n") {
      result += "\\n";
      i += 1;
      continue;
    }
    if (ch === "\r") {
      i += 1;
      continue;
    }
    if (ch === "\\") {
      const next = cleaned[i + 1];
      if (!next) {
        result += "\\\\";
        i += 1;
        continue;
      }
      if (next === '"' || next === "\\" || next === "/") {
        result += ch + next;
        i += 2;
        continue;
      }
      if (next === "u" && /^[0-9a-fA-F]{4}$/.test(cleaned.slice(i + 2, i + 6))) {
        result += cleaned.slice(i, i + 6);
        i += 6;
        continue;
      }
      // Preserve real JSON escapes unless they clearly start a LaTeX macro like \frac, \theta, \beta, \rho, \nabla.
      const rest = cleaned.slice(i + 1);
      const looksLikeLatex =
        (next === "f" && /^f(?:rac|orall)\b/.test(rest)) ||
        (next === "t" && /^t(?:heta|imes|ext|au|an|o|riangle)\b/.test(rest)) ||
        (next === "b" && /^b(?:eta|ar|inom|egin|ig)\b/.test(rest)) ||
        (next === "r" && /^r(?:ho|ightarrow|ight|angle|eal)\b/.test(rest)) ||
        (next === "n" && /^n(?:abla|u|eq|ot|mid)\b/.test(rest));
      if ((next === "n" || next === "r" || next === "t" || next === "b" || next === "f") && !looksLikeLatex) {
        result += ch + next;
        i += 2;
        continue;
      }
      result += "\\\\" + next;
      i += 2;
      continue;
    }
    result += ch;
    i += 1;
  }
  return result;
}

const FORMFEED_LATEX_RE = new RegExp(
  `${String.fromCharCode(12)}(?=rac\\b|orall\\b)`,
  "g",
);
const BACKSPACE_LATEX_RE = new RegExp(
  `${String.fromCharCode(8)}(?=eta\\b|ar\\b|inom\\b|egin\\b)`,
  "g",
);

function restoreLatexControlChars(value: unknown): unknown {
  if (typeof value === "string") {
    // Formfeed and backspace never belong in lecture prose; recover accidental \frac / \beta.
    return value
      .replace(FORMFEED_LATEX_RE, "\\f")
      .replace(BACKSPACE_LATEX_RE, "\\b")
      .replace(/\t(?=heta\b|imes\b|ext\b|au\b|an\b)/g, "\\t");
  }
  if (Array.isArray(value)) return value.map(restoreLatexControlChars);
  if (value && typeof value === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value)) {
      out[k] = restoreLatexControlChars(v);
    }
    return out;
  }
  return value;
}

function parseJsonObject(raw: string): Record<string, unknown> | null {
  const trimmed = raw.replace(/^\uFEFF/, "").trim();
  if (!trimmed) return null;
  for (const candidate of [trimmed, sanitizeJsonText(trimmed)]) {
    try {
      const parsed = JSON.parse(candidate);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return restoreLatexControlChars(parsed) as Record<string, unknown>;
      }
    } catch {
      // Try next strategy.
    }
  }
  return null;
}

function normalizeType(rawType: string): string {
  const lower = rawType.trim().toLowerCase();
  if (["flow", "flowchart", "pipeline", "sequence"].includes(lower)) return "flow";
  if (["bars", "bar", "weights", "mastery", "progress", "priority"].includes(lower)) return "bars";
  if (["compare", "comparison", "architecture", "diagram", "tabs", "groups"].includes(lower)) return "compare";
  if (["stepper", "steps", "walkthrough", "derivation"].includes(lower)) return "stepper";
  if (["quiz", "checkin", "check-in", "question", "mcq"].includes(lower)) return "quiz";
  return lower;
}

function inferBarValue(level: string | undefined, index: number, total: number): number {
  const text = (level || "").toLowerCase();
  if (text.includes("核心") || text.includes("必考") || text.includes("high")) return 100;
  if (text.includes("重要") || text.includes("medium")) return 80;
  if (text.includes("进阶") || text.includes("了解") || text.includes("low")) return 58;
  return clamp(Math.round(100 - (index / Math.max(total, 1)) * 35), 40, 100);
}

function normalizeAnswerIndex(rawAnswer: unknown, optionCount: number): number {
  if (typeof rawAnswer === "number" && Number.isFinite(rawAnswer)) {
    return clamp(Math.floor(rawAnswer), 0, Math.max(0, optionCount - 1));
  }
  if (typeof rawAnswer === "string") {
    const trimmed = rawAnswer.trim().toUpperCase();
    if (/^\d+$/.test(trimmed)) {
      return clamp(Number(trimmed), 0, Math.max(0, optionCount - 1));
    }
    if (/^[A-Z]$/.test(trimmed)) {
      return clamp(trimmed.charCodeAt(0) - 65, 0, Math.max(0, optionCount - 1));
    }
  }
  return 0;
}

export function parseInteractiveBlock(raw: string): ParseBlockResult {
  const obj = parseJsonObject(raw);
  if (!obj) {
    return { ok: false, error: "JSON 格式解析失败" };
  }
  const type = normalizeType(asString(obj.type));
  const title = asOptionalString(obj.title);
  const caption = asOptionalString(obj.caption);

  if (type === "flow") {
    const rawSteps = Array.isArray(obj.steps)
      ? obj.steps
      : Array.isArray(obj.nodes)
        ? obj.nodes
        : Array.isArray(obj.items)
          ? obj.items
          : [];
    const steps: FlowStep[] = rawSteps
      .map((item): FlowStep | null => {
        if (typeof item === "string" && item.trim()) {
          return { label: item.trim() };
        }
        if (item && typeof item === "object") {
          const rec = item as Record<string, unknown>;
          const label = asString(rec.label ?? rec.title ?? rec.text);
          if (!label) return null;
          return {
            label,
            badge: asOptionalString(rec.badge ?? rec.step),
            detail: asOptionalString(rec.detail ?? rec.description ?? rec.note),
          };
        }
        return null;
      })
      .filter((step): step is FlowStep => step !== null);
    if (steps.length === 0) {
      return { ok: false, error: "flow 组件缺少有效步骤" };
    }
    return { ok: true, data: { type: "flow", title, caption, steps } };
  }

  if (type === "bars") {
    const rawItems = Array.isArray(obj.items)
      ? obj.items
      : Array.isArray(obj.bars)
        ? obj.bars
        : [];
    const items: BarItem[] = rawItems
      .map((item, index): BarItem | null => {
        if (!item || typeof item !== "object") return null;
        const rec = item as Record<string, unknown>;
        const label = asString(rec.label ?? rec.title ?? rec.name);
        if (!label) return null;
        const level = asOptionalString(rec.level ?? rec.tag ?? rec.badge);
        const rawVal = rec.value ?? rec.score ?? rec.percent;
        const parsedVal =
          typeof rawVal === "number"
            ? rawVal
            : typeof rawVal === "string" && rawVal.trim() !== ""
              ? Number(rawVal)
              : NaN;
        const value = Number.isFinite(parsedVal)
          ? clamp(parsedVal, 0, 100)
          : inferBarValue(level, index, rawItems.length);
        return {
          label,
          level,
          value,
          description: asOptionalString(rec.description ?? rec.summary),
          detail: asOptionalString(rec.detail ?? rec.note),
        };
      })
      .filter((item): item is BarItem => item !== null);
    if (items.length === 0) {
      return { ok: false, error: "bars 组件缺少有效条目" };
    }
    return { ok: true, data: { type: "bars", title, caption, items } };
  }

  if (type === "compare") {
    const rawGroups = Array.isArray(obj.groups) ? obj.groups : [];
    const groups: CompareGroup[] = rawGroups
      .map((group): CompareGroup | null => {
        if (!group || typeof group !== "object") return null;
        const rec = group as Record<string, unknown>;
        const groupTitle = asString(rec.title ?? rec.label ?? rec.name);
        if (!groupTitle) return null;
        const rawItems = Array.isArray(rec.items) ? rec.items : [];
        const items: CompareGroupItem[] = rawItems
          .map((item): CompareGroupItem | null => {
            if (typeof item === "string" && item.trim()) return { label: item.trim() };
            if (item && typeof item === "object") {
              const itemRec = item as Record<string, unknown>;
              const label = asString(itemRec.label ?? itemRec.title ?? itemRec.name);
              if (!label) return null;
              return {
                label,
                detail: asOptionalString(itemRec.detail ?? itemRec.description),
              };
            }
            return null;
          })
          .filter((item): item is CompareGroupItem => item !== null);
        return {
          title: groupTitle,
          subtitle: asOptionalString(rec.subtitle),
          items,
          shared: asOptionalString(rec.shared ?? rec.footer),
          sharedDetail: asOptionalString(rec.sharedDetail ?? rec.shared_detail),
        };
      })
      .filter((group): group is CompareGroup => group !== null);

    const rawTabs = Array.isArray(obj.tabs)
      ? obj.tabs
      : !groups.length && Array.isArray(obj.items)
        ? obj.items
        : [];
    const tabs: CompareTab[] = rawTabs
      .map((tab): CompareTab | null => {
        if (!tab || typeof tab !== "object") return null;
        const rec = tab as Record<string, unknown>;
        const label = asString(rec.label ?? rec.title ?? rec.name);
        if (!label) return null;
        const points = Array.isArray(rec.points)
          ? rec.points.map(asString).filter(Boolean)
          : [];
        return {
          label,
          summary: asOptionalString(rec.summary ?? rec.description),
          points,
          example: asOptionalString(rec.example),
        };
      })
      .filter((tab): tab is CompareTab => tab !== null);

    if (groups.length === 0 && tabs.length === 0) {
      return { ok: false, error: "compare 组件缺少 groups 或 tabs" };
    }
    return {
      ok: true,
      data: {
        type: "compare",
        title,
        caption,
        groups: groups.length ? groups : undefined,
        tabs: tabs.length ? tabs : undefined,
      },
    };
  }

  if (type === "stepper") {
    const rawSteps = Array.isArray(obj.steps) ? obj.steps : [];
    const steps: StepperStep[] = rawSteps
      .map((step, index): StepperStep | null => {
        if (typeof step === "string" && step.trim()) {
          return { title: `步骤 ${index + 1}`, content: step.trim() };
        }
        if (step && typeof step === "object") {
          const rec = step as Record<string, unknown>;
          const content = asString(rec.content ?? rec.detail ?? rec.description);
          const stepTitle = asString(rec.title ?? rec.label) || `步骤 ${index + 1}`;
          const highlight = asOptionalString(rec.highlight ?? rec.formula);
          if (!content && !highlight) return null;
          return { title: stepTitle, highlight, content };
        }
        return null;
      })
      .filter((step): step is StepperStep => step !== null);
    if (steps.length === 0) {
      return { ok: false, error: "stepper 组件缺少有效步骤" };
    }
    return { ok: true, data: { type: "stepper", title, caption, steps } };
  }

  if (type === "quiz") {
    const question = asString(obj.question ?? obj.prompt);
    const rawOptions = Array.isArray(obj.options)
      ? obj.options
      : Array.isArray(obj.choices)
        ? obj.choices
        : [];
    const options = rawOptions.map(asString).filter(Boolean);
    if (!question || options.length < 2) {
      return { ok: false, error: "quiz 组件缺少题干或足够选项" };
    }
    const answer = normalizeAnswerIndex(
      obj.answer ?? obj.correctIndex ?? obj.correct,
      options.length,
    );
    return {
      ok: true,
      data: {
        type: "quiz",
        title,
        question,
        options,
        answer,
        explanation: asOptionalString(obj.explanation ?? obj.analysis),
      },
    };
  }

  return { ok: false, error: `不支持的交互块类型：${type || "未知"}` };
}
