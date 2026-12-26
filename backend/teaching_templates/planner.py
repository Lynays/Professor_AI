"""Resolve a reusable teaching style into a validated, durable course-specific plan."""
import json
import re

from fastapi import HTTPException
from pydantic import ValidationError
from backend.core.structured_output import StructuredOutputError, parse_output
from backend.teaching_templates.models import CoursePlan, TeachingSpec
from backend.teaching_templates.plan_feedback import plan_feedback
from backend.workflows.models import MaterialAnalysis, MaterialEvidence

BUDGETS = [(1000, 1400), (1600, 2200), (1800, 2500), (2300, 3200), (1400, 1900), (1900, 2800)]
_TABLE_FAILURE = "[Table extraction unavailable; do not invent source table rows.]"


def _source_pages(content):
    """Index only unambiguous page markers and complete tables from the saved extraction."""
    parts = re.split(r"(?m)^\[Page ([1-9][0-9]*)\]\r?\n", content)
    pages = {}
    for number, body in zip(parts[1::2], parts[2::2]):
        if number != str(len(pages) + 1):
            return {}
        text, marker, raw = body.replace("\r\n", "\n").rpartition("[Source tables, verbatim cells]\n")
        tables = []
        if not marker:
            text = body
        elif _TABLE_FAILURE not in text:
            try:
                tables = json.loads(raw)
            except (ValueError, RecursionError):
                pass
        pages[int(number)] = (text, tables)
    return pages


def _at(items, index):
    if isinstance(items, list) and index and index <= len(items):
        return items[index - 1]


def _locate(item, pages):
    def missing(reason):
        return MaterialEvidence(source="unverified", page=item.page if item.page in pages else None,
                                reason=reason)

    if item.source == "supplement":
        return MaterialEvidence(source="supplement", quote=item.quote, reason=item.reason)
    if item.source in ("unverified", "unknown"):
        return missing(item.reason or "来源未知。")
    if item.page not in pages or not item.quote.strip():
        return missing("缺少原页或原文。")
    text, tables = pages[item.page]
    if item.source == "table":
        table = _at(tables, item.table)
        header = _at(_at(table, 1), item.column)
        cell = _at(_at(table, item.row), item.column)
        if not item.header.strip() or header != item.header or cell != item.quote:
            return missing("原表、表头或单元格无法核对。")
        if item.unit and not re.search(r"(?<![a-zA-Z])" + re.escape(item.unit) + r"(?![a-zA-Z])", header + " " + cell):
            return missing("无法从原表核对单位。")
        return MaterialEvidence(source="table", page=item.page, table=item.table, row=item.row,
                                column=item.column, header=header, unit=item.unit, quote=cell)
    if item.quote not in text:
        return missing("原页找不到对应文字。")
    if item.source == "formula":
        if not item.conditions.strip() or item.conditions not in pages.get(item.condition_page, ("", []))[0]:
            return missing("公式适用条件无法在指定页核对。")
        return MaterialEvidence(source="formula", page=item.page, quote=item.quote,
                                condition_page=item.condition_page, conditions=item.conditions)
    return MaterialEvidence(source="text", page=item.page, quote=item.quote)


def _planning_material(material, content):
    if not material.evidence and _TABLE_FAILURE not in content:
        return material
    pages = _source_pages(content)
    evidence = [_locate(item, pages) for item in material.evidence]
    # Extraction failures are known without relying on the model to report them.
    # Replaying the admission checkpoint must not append the same gap twice.
    for page, (text, _) in pages.items():
        if _TABLE_FAILURE in text:
            gap = MaterialEvidence(source="unverified", page=page, reason="表格提取失败，不得补写原表行。")
            if gap not in evidence:
                evidence.append(gap)
    data = material.model_dump()
    if any(item.source == "unverified" for item in evidence):
        data.update(analysis_status="insufficient", reason=material.reason or "部分教材证据无法核对，见各条 reason。")
    return MaterialAnalysis.model_validate({**data, "evidence": evidence})


def fill_style(style, plan):
    data = plan.model_dump()
    data["units"] = [{**u, "min_chars": lo, "max_chars": hi}
                     for u, (lo, hi) in zip(data["units"], BUDGETS)]
    # Generated subject details cannot replace the user's selected teaching method or budgets.
    data["role"] = style.role + "\n本课专业角色：" + data["role"]
    data["student"] = style.student + "\n本课学生背景与待解释基础：" + data["student"]
    data["course_basis"] = style.course_basis + "\n本课范围：" + data["course_basis"]
    return TeachingSpec.model_validate({**style.model_dump(), **data, "resolved": True})


async def plan_course(flow):
    state, feedback = flow.state, []
    if state.pdf_path:
        state.material = _planning_material(state.material, state.pdf_content)
    while state.planning_attempts < 2:
        state.planning_attempts += 1
        flow.save_partial()  # Persist call admission; recovery cannot reset the retry budget.
        plan = None
        try:
            result = await flow._runner.arun("plan-teaching-course", state.model_dump(), context={
                "original_request": state.user_request,
                "teaching_style": state.teaching_spec.model_dump(),
                "request": state.request.model_dump(),
                "material": state.material.model_dump(),
                "pdf_source": state.pdf_content if state.pdf_path else "无教材；例子必须标注为自拟。",
                "student_profile": state.student_profile,
                "unit_budgets": BUDGETS,
                "validation_feedback": feedback,
            }, schema=CoursePlan)
            plan = parse_output(result, CoursePlan)
            state.teaching_spec = fill_style(state.teaching_spec, plan)
        except (StructuredOutputError, ValidationError) as exc:
            feedback = plan_feedback(exc, plan)
            continue
        flow.save_partial()
        return
    raise HTTPException(502, "主题课程规划未通过检查，请细化主题或改用自定义 Prompt")
