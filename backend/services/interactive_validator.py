"""Static validation for dual-track interactive Markdown blocks (Track A & Track B)."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from backend.core.interactive_guide import INTERACTIVE_FENCES, _is_fence_close, _parse_fence_open
from backend.models.visual_context import ELLIPSE
from backend.services.visual_blocks import TeachingMarkdown, _TRAILING_COMMA, invalid_json_constant
from backend.teaching_templates.writer import character_count

_LIMITS_PATH = Path(__file__).resolve().parents[2] / "shared" / "visual-state-limits.json"
VISUAL_STATE_LIMITS: dict[str, int] = json.loads(_LIMITS_PATH.read_text(encoding="utf-8"))

_CANONICAL_BLOCK_TYPES = frozenset({"flow", "bars", "compare", "stepper", "quiz", "experiment"})
_TYPE_ALIASES: dict[str, str] = {
    "flowchart": "flow",
    "pipeline": "flow",
    "sequence": "flow",
    "bar": "bars",
    "weights": "bars",
    "mastery": "bars",
    "progress": "bars",
    "priority": "bars",
    "comparison": "compare",
    "architecture": "compare",
    "diagram": "compare",
    "tabs": "compare",
    "groups": "compare",
    "steps": "stepper",
    "walkthrough": "stepper",
    "derivation": "stepper",
    "checkin": "quiz",
    "check-in": "quiz",
    "question": "quiz",
    "mcq": "quiz",
}

_EXTERNAL_RESOURCE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"""<script\b[^>]*\bsrc\s*=\s*["']\s*https?:""", re.I), "禁止在 interactive-visual 中引用外部 <script src>"),
    (re.compile(r"""<link\b[^>]*\bhref\s*=\s*["']\s*https?:""", re.I), "禁止在 interactive-visual 中引用外部 <link href>"),
    (re.compile(r"""@import\s+(?:url\(\s*)?["']?\s*https?:""", re.I), "禁止在 interactive-visual 中使用外部 @import 样式"),
    (re.compile(r"""<img\b[^>]*\bsrc\s*=\s*["']\s*https?:""", re.I), "禁止在 interactive-visual 中引用外部 <img src>"),
    (re.compile(r"""\bfetch\s*\(\s*["']\s*https?:""", re.I), "禁止在 interactive-visual 中调用外部 fetch()"),
]
_INTERACTIVE_CONTROL_RE = re.compile(r"<(?:input|button|select)\b|\baddEventListener\s*\(", re.I)
_REPORT_STATE_CALL_RE = re.compile(r"ProfessorViz\s*(?:\?\.)?\.\s*reportState\s*\(")
_HTML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")
_SCRIPT_BODY_RE = re.compile(r"<script\b[^>]*>[\s\S]*?</script\s*>", re.I)


class BlockIssue(BaseModel):
    severity: Literal["error", "warning"]
    code: str
    line: int
    block_kind: Literal["block", "visual", "markdown"]
    message: str


class MarkdownValidationReport(BaseModel):
    ok: bool
    errors: list[BlockIssue]
    warnings: list[BlockIssue]
    stats: dict[str, Any]


def _as_str(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return ""


def _find_unclosed_fences(lines: list[str]) -> list[tuple[int, str]]:
    active: tuple[str, int, str, int] | None = None
    for idx, line in enumerate(lines, start=1):
        if active is not None:
            char, count, _lang, _start = active
            if _is_fence_close(line, char, count):
                active = None
            continue
        opened = _parse_fence_open(line)
        if opened is not None:
            char, count, lang = opened
            active = (char, count, lang, idx)
    if active is None:
        return []
    _, _, lang, start = active
    return [(start, lang)]


def _parse_quiz_answer(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return None
    if isinstance(value, str):
        cleaned = value.strip().upper()
        if re.fullmatch(r"\d+", cleaned):
            return int(cleaned)
        if re.fullmatch(r"[A-Z]", cleaned):
            return ord(cleaned) - 65
    return None


def _parse_numeric(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else None
    if isinstance(value, str) and value.strip():
        try:
            num = float(value.strip())
        except ValueError:
            return None
        return num if math.isfinite(num) else None
    return None


def _validate_track_a(
    code: str,
    line: int,
    errors: list[BlockIssue],
    warnings: list[BlockIssue],
    block_types: dict[str, int],
) -> None:
    text = code.strip().removeprefix("\ufeff").strip()
    if not text:
        errors.append(BlockIssue(
            severity="error",
            code="BLOCK_EMPTY_JSON",
            line=line,
            block_kind="block",
            message="interactive-block 内容为空，请填写合法 JSON 对象。",
        ))
        return

    parsed: Any = None
    try:
        parsed = json.loads(text, parse_constant=invalid_json_constant)
    except (ValueError, RecursionError) as strict_exc:
        repaired = _TRAILING_COMMA.sub(lambda m: m[1] or "", text)
        if repaired != text:
            try:
                parsed = json.loads(repaired, parse_constant=invalid_json_constant)
                warnings.append(BlockIssue(
                    severity="warning",
                    code="BLOCK_TRAILING_COMMA",
                    line=line,
                    block_kind="block",
                    message="JSON 含有尾随逗号，建议移除以保证严格 JSON 兼容。",
                ))
            except (ValueError, RecursionError):
                parsed = None
        if parsed is None:
            detail = str(strict_exc)
            hint = ""
            if isinstance(strict_exc, json.JSONDecodeError):
                detail = f"第 {strict_exc.lineno} 行第 {strict_exc.colno} 列：{strict_exc.msg}"
                if "escape" in strict_exc.msg.lower():
                    hint = "（若包含 LaTeX/KaTeX 公式，JSON 内反斜杠必须双写，例如 \\\\frac、\\\\lambda）"
            errors.append(BlockIssue(
                severity="error",
                code="BLOCK_INVALID_JSON",
                line=line,
                block_kind="block",
                message=f"interactive-block JSON 解析失败：{detail}{hint}",
            ))
            return

    if not isinstance(parsed, dict):
        errors.append(BlockIssue(
            severity="error",
            code="BLOCK_NOT_OBJECT",
            line=line,
            block_kind="block",
            message="interactive-block 顶层必须是 JSON 对象（{...}）。",
        ))
        return

    raw_type = _as_str(parsed.get("type")).lower()
    if not raw_type:
        errors.append(BlockIssue(
            severity="error",
            code="BLOCK_UNKNOWN_TYPE",
            line=line,
            block_kind="block",
            message="interactive-block 缺少 type 字段，允许值：flow、bars、compare、stepper、quiz、experiment。",
        ))
        return

    if raw_type in _TYPE_ALIASES:
        canonical = _TYPE_ALIASES[raw_type]
        warnings.append(BlockIssue(
            severity="warning",
            code="BLOCK_TYPE_ALIAS",
            line=line,
            block_kind="block",
            message=f"interactive-block 使用了别名 type='{raw_type}'，建议改为规范类型 '{canonical}'。",
        ))
    elif raw_type in _CANONICAL_BLOCK_TYPES:
        canonical = raw_type
    else:
        errors.append(BlockIssue(
            severity="error",
            code="BLOCK_UNKNOWN_TYPE",
            line=line,
            block_kind="block",
            message=f"不支持的 interactive-block 类型 '{raw_type}'，允许值：flow、bars、compare、stepper、quiz、experiment。",
        ))
        return

    block_types[canonical] = block_types.get(canonical, 0) + 1

    if canonical == "experiment":
        if parsed.get("template") != ELLIPSE:
            errors.append(BlockIssue(
                severity="error",
                code="EXPERIMENT_INVALID_TEMPLATE",
                line=line,
                block_kind="block",
                message=f"experiment 块的 template 必须为 '{ELLIPSE}'。",
            ))
        return

    if canonical == "flow":
        raw_steps = (
            parsed.get("steps")
            if isinstance(parsed.get("steps"), list)
            else parsed.get("nodes")
            if isinstance(parsed.get("nodes"), list)
            else parsed.get("items")
            if isinstance(parsed.get("items"), list)
            else None
        )
        if not raw_steps:
            errors.append(BlockIssue(
                severity="error",
                code="FLOW_INVALID_STEPS",
                line=line,
                block_kind="block",
                message="flow 块缺少非空 steps 数组。",
            ))
            return
        for idx, item in enumerate(raw_steps):
            if isinstance(item, str) and item.strip():
                continue
            if isinstance(item, dict) and _as_str(item.get("label") or item.get("title") or item.get("text")):
                continue
            errors.append(BlockIssue(
                severity="error",
                code="FLOW_INVALID_STEPS",
                line=line,
                block_kind="block",
                message=f"flow 块第 {idx + 1} 个步骤缺少非空 label。",
            ))
        return

    if canonical == "bars":
        raw_items = (
            parsed.get("items")
            if isinstance(parsed.get("items"), list)
            else parsed.get("bars")
            if isinstance(parsed.get("bars"), list)
            else None
        )
        if not raw_items:
            errors.append(BlockIssue(
                severity="error",
                code="BARS_INVALID_ITEMS",
                line=line,
                block_kind="block",
                message="bars 块缺少非空 items 数组。",
            ))
            return
        has_numeric = False
        for idx, item in enumerate(raw_items):
            if not isinstance(item, dict) or not _as_str(item.get("label") or item.get("title") or item.get("name")):
                errors.append(BlockIssue(
                    severity="error",
                    code="BARS_INVALID_ITEMS",
                    line=line,
                    block_kind="block",
                    message=f"bars 块第 {idx + 1} 项缺少非空 label。",
                ))
                continue
            for key in ("value", "score", "percent"):
                if key in item and item[key] is not None:
                    has_numeric = True
                    num = _parse_numeric(item[key])
                    if num is None or num < 0 or num > 100:
                        errors.append(BlockIssue(
                            severity="error",
                            code="BARS_VALUE_OUT_OF_RANGE",
                            line=line,
                            block_kind="block",
                            message=f"bars 块第 {idx + 1} 项的 {key}={item[key]!r} 必须是 0 到 100 之间的有限数。",
                        ))
                    break
        if has_numeric and not _as_str(parsed.get("caption")):
            warnings.append(BlockIssue(
                severity="warning",
                code="BARS_MISSING_CAPTION",
                line=line,
                block_kind="block",
                message="bars 块包含数值字段但缺少 caption，建议在 caption 中说明数据来源、计算规则或注明“示例”。",
            ))
        return

    if canonical == "compare":
        raw_groups = parsed.get("groups")
        raw_tabs = parsed.get("tabs")
        if raw_groups is None and raw_tabs is None and isinstance(parsed.get("items"), list):
            raw_tabs = parsed.get("items")
        valid_groups = 0
        valid_tabs = 0
        if raw_groups is not None:
            if not isinstance(raw_groups, list):
                errors.append(BlockIssue(
                    severity="error",
                    code="COMPARE_INVALID_GROUP",
                    line=line,
                    block_kind="block",
                    message="compare 块的 groups 必须是数组。",
                ))
            else:
                for idx, group in enumerate(raw_groups):
                    if not isinstance(group, dict) or not _as_str(group.get("title") or group.get("label") or group.get("name")):
                        errors.append(BlockIssue(
                            severity="error",
                            code="COMPARE_INVALID_GROUP",
                            line=line,
                            block_kind="block",
                            message=f"compare 块 groups[{idx}] 缺少非空 title。",
                        ))
                    else:
                        valid_groups += 1
        if raw_tabs is not None:
            if not isinstance(raw_tabs, list):
                errors.append(BlockIssue(
                    severity="error",
                    code="COMPARE_INVALID_TAB",
                    line=line,
                    block_kind="block",
                    message="compare 块的 tabs 必须是数组。",
                ))
            else:
                for idx, tab in enumerate(raw_tabs):
                    if not isinstance(tab, dict) or not _as_str(tab.get("label") or tab.get("title") or tab.get("name")):
                        errors.append(BlockIssue(
                            severity="error",
                            code="COMPARE_INVALID_TAB",
                            line=line,
                            block_kind="block",
                            message=f"compare 块 tabs[{idx}] 缺少非空 label。",
                        ))
                        continue
                    points = tab.get("points")
                    if not isinstance(points, list) or any(not isinstance(p, str) or not p.strip() for p in points):
                        errors.append(BlockIssue(
                            severity="error",
                            code="COMPARE_INVALID_TAB",
                            line=line,
                            block_kind="block",
                            message=f"compare 块 tabs[{idx}] 的 points 必须为非空字符串数组。",
                        ))
                        continue
                    valid_tabs += 1
        if valid_groups == 0 and valid_tabs == 0:
            errors.append(BlockIssue(
                severity="error",
                code="COMPARE_EMPTY",
                line=line,
                block_kind="block",
                message="compare 块必须至少包含一个有效的 groups 或 tabs 项。",
            ))
        return

    if canonical == "stepper":
        raw_steps = parsed.get("steps")
        if not isinstance(raw_steps, list) or not raw_steps:
            errors.append(BlockIssue(
                severity="error",
                code="STEPPER_INVALID_STEPS",
                line=line,
                block_kind="block",
                message="stepper 块缺少非空 steps 数组。",
            ))
            return
        for idx, step in enumerate(raw_steps):
            if isinstance(step, str) and step.strip():
                continue
            if isinstance(step, dict):
                has_content = bool(_as_str(step.get("content") or step.get("detail") or step.get("description")))
                has_highlight = bool(_as_str(step.get("highlight") or step.get("formula")))
                if has_content or has_highlight:
                    continue
            errors.append(BlockIssue(
                severity="error",
                code="STEPPER_INVALID_STEPS",
                line=line,
                block_kind="block",
                message=f"stepper 块第 {idx + 1} 步必须至少包含非空 content 或 highlight。",
            ))
        return

    if canonical == "quiz":
        question = _as_str(parsed.get("question") or parsed.get("prompt"))
        if not question:
            errors.append(BlockIssue(
                severity="error",
                code="QUIZ_MISSING_QUESTION",
                line=line,
                block_kind="block",
                message="quiz 块缺少非空 question 题干。",
            ))
        raw_options = (
            parsed.get("options")
            if isinstance(parsed.get("options"), list)
            else parsed.get("choices")
            if isinstance(parsed.get("choices"), list)
            else []
        )
        normalized_options = [_as_str(item) for item in raw_options]
        non_empty_options = [opt for opt in normalized_options if opt]
        if len(non_empty_options) < 2:
            errors.append(BlockIssue(
                severity="error",
                code="QUIZ_INSUFFICIENT_OPTIONS",
                line=line,
                block_kind="block",
                message="quiz 块至少需要 2 个非空选项（options）。",
            ))
        else:
            raw_answer = (
                parsed.get("answer")
                if "answer" in parsed
                else parsed.get("correctIndex")
                if "correctIndex" in parsed
                else parsed.get("correct")
            )
            answer_index = _parse_quiz_answer(raw_answer)
            if (
                answer_index is None
                or answer_index < 0
                or answer_index >= len(normalized_options)
                or not normalized_options[answer_index]
            ):
                errors.append(BlockIssue(
                    severity="error",
                    code="QUIZ_INVALID_ANSWER",
                    line=line,
                    block_kind="block",
                    message=(
                        f"quiz 块的 answer={raw_answer!r} 无效；"
                        f"必须为 0 到 {len(non_empty_options) - 1} 的整数（或单字母 A-{chr(64 + len(non_empty_options))}）。"
                    ),
                ))
        if not _as_str(parsed.get("explanation") or parsed.get("analysis")):
            warnings.append(BlockIssue(
                severity="warning",
                code="QUIZ_MISSING_EXPLANATION",
                line=line,
                block_kind="block",
                message="quiz 块缺少 explanation 解析，建议补充以便学生核对思路。",
            ))


def _extract_balanced_object(text: str, start_brace: int) -> str | None:
    depth = 0
    in_string: str | None = None
    escaped = False
    for idx in range(start_brace, len(text)):
        ch = text[idx]
        if in_string is not None:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_string:
                in_string = None
            continue
        if ch in ("'", '"', "`"):
            in_string = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start_brace:idx + 1]
    return None


def _check_literal_report_state_limits(code: str, line: int, warnings: list[BlockIssue]) -> None:
    max_summary = VISUAL_STATE_LIMITS["summary"]
    max_fields = VISUAL_STATE_LIMITS["fields"]
    max_bytes = VISUAL_STATE_LIMITS["bytes"]
    for match in _REPORT_STATE_CALL_RE.finditer(code):
        cursor = match.end()
        while cursor < len(code) and code[cursor].isspace():
            cursor += 1
        if cursor >= len(code) or code[cursor] != "{":
            continue
        snippet = _extract_balanced_object(code, cursor)
        if not snippet:
            continue
        # Only try parsing pure JSON literal payloads; dynamic JS expressions are skipped cleanly.
        try:
            payload = json.loads(snippet, parse_constant=invalid_json_constant)
        except ValueError:
            continue
        if not isinstance(payload, dict):
            continue
        encoded_len = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        if encoded_len > max_bytes:
            warnings.append(BlockIssue(
                severity="warning",
                code="VISUAL_STATE_LIMIT",
                line=line,
                block_kind="visual",
                message=f"ProfessorViz.reportState 字面量字节数 {encoded_len} 超过上限 {max_bytes} 字节。",
            ))
        summary = payload.get("summary")
        if isinstance(summary, str) and len(summary) > max_summary:
            warnings.append(BlockIssue(
                severity="warning",
                code="VISUAL_STATE_LIMIT",
                line=line,
                block_kind="visual",
                message=f"ProfessorViz.reportState 的 summary 长度 {len(summary)} 超过上限 {max_summary} 字符。",
            ))
        for field_name in ("params", "metrics"):
            bucket = payload.get(field_name)
            if isinstance(bucket, dict) and len(bucket) > max_fields:
                warnings.append(BlockIssue(
                    severity="warning",
                    code="VISUAL_STATE_LIMIT",
                    line=line,
                    block_kind="visual",
                    message=f"ProfessorViz.reportState 的 {field_name} 含 {len(bucket)} 项，超过上限 {max_fields} 项。",
                ))


def _validate_track_b(
    code: str,
    line: int,
    errors: list[BlockIssue],
    warnings: list[BlockIssue],
) -> None:
    cleaned = code.removeprefix("\ufeff").strip()
    if not cleaned:
        errors.append(BlockIssue(
            severity="error",
            code="VISUAL_EMPTY",
            line=line,
            block_kind="visual",
            message="interactive-visual 内容为空，请编写自包含 HTML/SVG/JS 代码。",
        ))
        return

    meta_match = re.match(r"^<!--\s*([\s\S]*?)\s*-->", cleaned)
    has_title = False
    if meta_match:
        for part in meta_match.group(1).split("|"):
            if ":" not in part:
                continue
            key, val = part.split(":", 1)
            key = key.strip().lower()
            val = val.strip()
            if key == "title" and val:
                has_title = True
            elif key in ("canvas", "theme") and val and val.lower() not in ("dark", "theme"):
                warnings.append(BlockIssue(
                    severity="warning",
                    code="VISUAL_INVALID_CANVAS",
                    line=line,
                    block_kind="visual",
                    message=f"元信息头 canvas='{val}' 不被识别，建议使用 dark 或 theme。",
                ))
            elif key == "height" and val:
                num = _parse_numeric(val)
                if num is None or num < 140 or num > 720:
                    warnings.append(BlockIssue(
                        severity="warning",
                        code="VISUAL_INVALID_HEIGHT",
                        line=line,
                        block_kind="visual",
                        message=f"元信息头 height='{val}' 建议设为 140 到 720 之间的整数。",
                    ))
    if not has_title:
        has_fallback_title = bool(
            re.search(r"<title[^>]*>[\s\S]+?</title>", cleaned, re.I)
            or re.search(r"<h[1-4][^>]*>[^<]{2,60}</h[1-4]>", cleaned, re.I)
        )
        if not has_fallback_title:
            warnings.append(BlockIssue(
                severity="warning",
                code="VISUAL_MISSING_TITLE",
                line=line,
                block_kind="visual",
                message="建议在 interactive-visual 首行补充元信息注释，例如 <!-- title: 图解标题 | canvas: dark -->。",
            ))

    for pattern, message in _EXTERNAL_RESOURCE_PATTERNS:
        if pattern.search(cleaned):
            errors.append(BlockIssue(
                severity="error",
                code="VISUAL_EXTERNAL_URL",
                line=line,
                block_kind="visual",
                message=f"{message}；interactive-visual 必须完全自包含（内联 SVG/CSS/JS）。",
            ))

    without_comments = _HTML_COMMENT_RE.sub("", cleaned)
    script_opens = len(re.findall(r"<script\b[^>]*>", without_comments, re.I))
    script_closes = len(re.findall(r"</script\s*>", without_comments, re.I))
    if script_opens != script_closes:
        errors.append(BlockIssue(
            severity="error",
            code="VISUAL_UNBALANCED_TAGS",
            line=line,
            block_kind="visual",
            message=f"<script> 与 </script> 标签不成对（开始 {script_opens} 个，闭合 {script_closes} 个）。",
        ))

    html_without_scripts = _SCRIPT_BODY_RE.sub("", without_comments)
    svg_opens = len(re.findall(r"<svg\b(?![^>]*/>)[^>]*>", html_without_scripts, re.I))
    svg_closes = len(re.findall(r"</svg\s*>", html_without_scripts, re.I))
    if svg_opens != svg_closes:
        errors.append(BlockIssue(
            severity="error",
            code="VISUAL_UNBALANCED_TAGS",
            line=line,
            block_kind="visual",
            message=f"<svg> 与 </svg> 标签不成对（开始 {svg_opens} 个，闭合 {svg_closes} 个）。",
        ))

    if _INTERACTIVE_CONTROL_RE.search(without_comments) and not _REPORT_STATE_CALL_RE.search(without_comments):
        warnings.append(BlockIssue(
            severity="warning",
            code="VISUAL_MISSING_REPORT_STATE",
            line=line,
            block_kind="visual",
            message="检测到交互控件，建议在绘制与操作后调用 window.ProfessorViz.reportState({summary, params, metrics}) 以支持课堂引用追问。",
        ))

    _check_literal_report_state_limits(without_comments, line, warnings)


def validate_markdown_content(markdown: str) -> MarkdownValidationReport:
    """Validate lecture Markdown and all embedded dual-track interactive blocks."""
    normalized = (markdown or "").replace("\r\n", "\n").replace("\r", "\n")
    errors: list[BlockIssue] = []
    warnings: list[BlockIssue] = []
    block_types: dict[str, int] = {}

    if not normalized.strip():
        errors.append(BlockIssue(
            severity="error",
            code="MARKDOWN_EMPTY",
            line=1,
            block_kind="markdown",
            message="讲义 Markdown 内容为空。",
        ))
        return MarkdownValidationReport(
            ok=False,
            errors=errors,
            warnings=warnings,
            stats={
                "char_count": 0,
                "heading_count": 0,
                "section_count": 0,
                "block_count": 0,
                "visual_count": 0,
                "block_types": {},
            },
        )

    lines = normalized.split("\n")
    for start_line, lang in _find_unclosed_fences(lines):
        block_kind: Literal["block", "visual", "markdown"] = (
            "block" if lang == "interactive-block"
            else "visual" if lang in INTERACTIVE_FENCES
            else "markdown"
        )
        errors.append(BlockIssue(
            severity="error",
            code="UNCLOSED_FENCE",
            line=start_line,
            block_kind=block_kind,
            message=f"第 {start_line} 行打开的代码围栏（{lang or '无语言标识'}）未闭合。",
        ))

    document = TeachingMarkdown(normalized)
    if not document.headings:
        warnings.append(BlockIssue(
            severity="warning",
            code="MARKDOWN_NO_HEADING",
            line=1,
            block_kind="markdown",
            message="讲义未检测到 Markdown 标题（# / ##），建议补充清晰的章节结构。",
        ))

    block_count = 0
    visual_count = 0
    for fence in document.fences:
        if fence.kind == "block":
            block_count += 1
            _validate_track_a(fence.code, fence.start, errors, warnings, block_types)
        else:
            visual_count += 1
            _validate_track_b(fence.code, fence.start, errors, warnings)

    return MarkdownValidationReport(
        ok=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        stats={
            "char_count": character_count(normalized),
            "heading_count": len(document.headings),
            "section_count": len(document.sections()),
            "block_count": block_count,
            "visual_count": visual_count,
            "block_types": block_types,
        },
    )
