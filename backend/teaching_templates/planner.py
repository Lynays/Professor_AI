"""Resolve a reusable teaching style into a validated, durable course-specific plan."""
from fastapi import HTTPException
from backend.core.structured_output import parse_output
from backend.teaching_templates.models import CoursePlan, TeachingSpec

BUDGETS = [(1000, 1400), (1600, 2200), (1800, 2500), (2300, 3200), (1400, 1900), (1900, 2800)]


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
    while state.planning_attempts < 2:
        state.planning_attempts += 1
        flow.save_partial()  # Persist call admission; recovery cannot reset the retry budget.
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
        except (ValueError, HTTPException) as exc:
            # Type/coverage errors get one correction; transport/provider failures stay visible.
            if isinstance(exc, HTTPException) and exc.status_code != 502:
                raise
            feedback = [str(exc)]
            continue
        flow.save_partial()
        return
    raise HTTPException(502, "主题课程规划未通过检查，请细化主题或改用自定义 Prompt")
