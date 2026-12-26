"""Internal CoursePlan correction hints. Never echo validation inputs or error text."""
import json
import re
from itertools import islice

from pydantic import ValidationError

from backend.core.structured_output import StructuredOutputError
from backend.teaching_templates.models import CoursePlan, Goal, PlannedUnit, Term

_FIELDS = set().union(*(model.model_fields for model in (CoursePlan, Goal, PlannedUnit, Term)))
_LIMIT = 5


def _field_hint(error):
    path = ""
    for part in error["loc"]:
        if isinstance(part, int):
            path += f"[{part}]"
        elif part in _FIELDS:
            path += ("." if path else "") + part
        else:
            break
    kind = error["type"]
    if path == "units" and kind in ("missing", "too_short", "too_long", "list_type"):
        return "units 必须是恰好包含 6 个单元的数组。"
    expected = {
        "missing": "补齐必填字段",
        "string_type": "改为字符串",
        "string_too_short": "填写非空字符串",
        "list_type": "改为数组",
        "model_type": "改为符合结构的对象",
        "too_short": "至少填写一项",
        "too_long": "减少到 Schema 规定的上限",
    }
    return f"{path or 'CoursePlan'} 请{expected.get(kind, '按 Schema 修正类型或取值')}。"


def _alignment_hints(plan):
    """Localize cross-field failures reported at the root of TeachingSpec."""
    goals, terms = {}, {}
    for i, goal in enumerate(plan.goals):
        if goal.id in goals:
            yield f"goals[{i}].id 与 goals[{goals[goal.id]}].id 重复，请使用唯一 ID 并同步引用。"
        goals[goal.id] = i
    for i, term in enumerate(plan.terms):
        if term.english in terms:
            yield f"terms[{i}].english 与 terms[{terms[term.english]}].english 重复，请合并重复术语。"
        terms[term.english] = i

    covered, introduced = set(), {}
    index = 0
    for i, unit in enumerate(plan.units):
        for j, goal_id in enumerate(unit.goal_ids):
            if goal_id not in goals:
                label = goal_id if re.fullmatch(r"G[0-9]{1,3}", goal_id) else "目标 ID"
                yield (f"第 {i + 1} 单元 units[{i}].goal_ids[{j}] 引用了不存在的{label}。"
                       "请从 goals 中选择已有 ID。")
            covered.add(goal_id)
        for j, term in enumerate(unit.introduce_terms):
            path = f"units[{i}].introduce_terms[{j}]"
            if term not in terms:
                yield f"{path} 请使用 terms 中已有的英文术语。"
            elif term in introduced:
                yield f"{path} 与 {introduced[term]} 重复，每个术语只引入一次。"
            introduced[term] = path
        for j, topic in enumerate(unit.topics):
            if index >= len(plan.course_order) or topic != plan.course_order[index]:
                yield (f"units[{i}].topics[{j}] 与 course_order[{index}] 不一致。"
                       "请使各单元主题展平后与 course_order 的内容、数量和顺序完全一致。")
            index += 1
    if index < len(plan.course_order):
        yield f"course_order[{index}] 起缺少对应的单元主题，请补齐 units 中的 topics。"
    for goal_id, i in goals.items():
        if goal_id not in covered:
            yield f"goals[{i}].id 未被覆盖，请在对应单元的 goal_ids 中引用。"
    for term, i in terms.items():
        if term not in introduced:
            yield f"terms[{i}].english 缺少首次引入，请在一个单元的 introduce_terms 中列出。"


def _json_hint(line=None, column=None):
    position = f" 第 {line} 行第 {column} 列" if line and column else ""
    return [f"JSON{position}解析失败，请只返回合法的完整 CoursePlan JSON 对象。"]


def plan_feedback(exc, plan=None):
    cause = exc.__cause__ if isinstance(exc, StructuredOutputError) else exc
    if isinstance(cause, json.JSONDecodeError):
        return _json_hint(cause.lineno, cause.colno)
    hints = []
    if plan is not None:
        hints = list(islice(_alignment_hints(plan), _LIMIT))
    elif isinstance(cause, ValidationError):
        errors = cause.errors(include_input=False, include_url=False)
        for error in errors:
            if error["type"] == "json_invalid":
                # SDK validation uses Pydantic's JSON parser. Only its numeric
                # position may leave this boundary, never the raw diagnostic.
                detail = error.get("ctx", {}).get("error", "")
                position = re.search(r"at line ([0-9]{1,10}) column ([0-9]{1,10})\Z", detail)
                return _json_hint(*position.groups()) if position else _json_hint()
        hints = [_field_hint(error) for error in errors[:_LIMIT]]
    if not hints:
        hints = ["请按 Schema 检查 CoursePlan 的字段和单元映射。"]
    return [*hints, "数组下标从 0 开始。保留其余有效字段，只修正上述问题，返回完整 CoursePlan。"]
