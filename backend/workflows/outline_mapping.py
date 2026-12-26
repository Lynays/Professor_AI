"""Check outline decisions against the frozen plan, never derive a competing plan."""
from fastapi import HTTPException

from backend.workflows.models import Dependencies, LectureState, OutlineReview, TeachingOutline


def check_dependencies(state: LectureState, dependencies: Dependencies):
    units = state.teaching_spec.units
    if dependencies.plan_conflict.strip():
        raise HTTPException(502, "前置知识与课程计划冲突，无法在原单元补足，请调整课程范围后重试")
    if units and any(not p.before_unit or p.before_unit > len(units) for p in dependencies.prerequisites or ()):
        raise HTTPException(502, "前置知识指向的计划单元无效，请重试")
    if units and dependencies.recommended_order:
        # A legacy suggestion must not become a second schedule.
        return dependencies.model_copy(update={"recommended_order": []})
    return dependencies


def _references(state):
    return {n for n, e in enumerate(state.material.evidence, 1)
            if state.pdf_path and e.page and e.source in ("text", "table", "formula")}


def _issues(state: LectureState, outline: TeachingOutline):
    """Yield (one-based position, reason). No positional guesses for unmapped v1 data."""
    units = state.teaching_spec.units
    items = outline.lesson_flow
    dependencies = state.dependencies
    if outline.mapping_version == 1 and dependencies.prerequisites is None:
        return
    valid = _references(state)
    for n, item in enumerate(items, 1):
        if not set(item.evidence_ids) <= valid:
            yield n, "evidence_ids 没有可核对的教材定位"
        if not units:
            if item.goal_ids or item.unit_index is not None or item.introduce_terms:
                yield n, "自定义章节不得虚构计划映射"
        elif n > len(units):
            yield n, "超出计划单元范围"
        else:
            unit = units[n - 1]
            if item.unit_index != n:
                yield n, "unit_index 与计划位置不符"
            # TeachingSpec validates flattened course_order, goal coverage and
            # once-only term assignments. Exact slices also catch boundary drift.
            for field in ("topics", "goal_ids", "introduce_terms"):
                if getattr(item, field) != getattr(unit, field):
                    yield n, f"{field} 与冻结计划不符"
    for n in range(len(items) + 1, len(units) + 1):
        yield n, "缺少计划单元"

    for p in dependencies.prerequisites or ():
        if p.kind == "optional":
            continue
        first_use = next((n for n, item in enumerate(items, 1)
                          if p.concept in item.concepts or p.concept in item.topics
                          or p.concept in item.introduce_terms), len(items))
        deadline = min(first_use, p.before_unit) if units else first_use
        if not any(p.prerequisite in item.prerequisites for item in items[:deadline]):
            yield deadline, f"须在使用前补足前置知识「{p.prerequisite}」"
    for foundation in dependencies.required_prerequisites + dependencies.must_explain_before_main_topic:
        if foundation not in items[0].prerequisites:
            yield 1, f"须先讲解「{foundation}」"


def checked_review(state: LectureState, review: OutlineReview) -> OutlineReview:
    affected = set(review.affected_units)
    suggestions = list(review.repair_suggestions)
    limit = max(len(state.teaching_spec.units), len(state.outline.lesson_flow))
    if any(n < 1 or n > limit for n in affected):
        raise HTTPException(502, "大纲检查报告的问题位置无效，请重试")
    for n, reason in _issues(state, state.outline):
        affected.add(n)
        message = f"第 {n} 项：{reason}"
        if message not in suggestions:
            suggestions.append(message)
    return review.model_copy(update=dict(affected_units=sorted(affected), repair_suggestions=suggestions,
                                         repair_needed=review.repair_needed or bool(affected)))


def checked_revision(state: LectureState, candidate: TeachingOutline) -> TeachingOutline:
    original = state.outline
    if candidate.mapping_version < original.mapping_version:
        raise HTTPException(502, "大纲修订丢失计划映射，请重试")
    problem = next(_issues(state, candidate), None)
    if problem:
        raise HTTPException(502, f"大纲修订未通过检查，第 {problem[0]} 项：{problem[1]}")
    if original.mapping_version == 1:
        return candidate

    affected = set(state.review.affected_units)
    valid = _references(state)
    items = list(candidate.lesson_flow)
    for n, item in enumerate(original.lesson_flow, 1):
        if n > len(items):
            if state.teaching_spec.units and n > len(state.teaching_spec.units):
                continue  # Removing an extra, unplanned unit.
            raise HTTPException(502, "大纲修订遗漏原有章节，请重试")
        if n not in affected:
            items[n - 1] = item.model_copy(deep=True)
        elif not (set(item.evidence_ids) & valid) <= set(items[n - 1].evidence_ids):
            raise HTTPException(502, f"大纲修订丢失第 {n} 项教材定位，请重试")
    result = candidate.model_copy(update={"lesson_flow": items})
    if state.review.repair_needed and result == original:
        raise HTTPException(502, "大纲修订缺少有效的问题定位或未修改对应内容，请重试")
    if next(_issues(state, result), None):
        raise HTTPException(502, "保留原有章节后仍未满足大纲依赖，请重试")
    return result
