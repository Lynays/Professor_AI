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
        taught_earlier = not units and any(p.prerequisite in _core(item) for item in items[:deadline - 1])
        if not taught_earlier and not any(p.prerequisite in item.prerequisites for item in items[:deadline]):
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


def _planned_origins(state):
    """Map frozen units to original row numbers. A missing unit has no origin."""
    units = state.teaching_spec.units
    origins = {}
    extras = []
    for position, old in enumerate(state.outline.lesson_flow, 1):
        scores = {n: sum((old.unit_index == n, old.goal_ids == unit.goal_ids, old.topics == unit.topics))
                  for n, unit in enumerate(units, 1)}
        best = max(scores.values())
        matches = [n for n, score in scores.items() if score == best]
        if best < 2:
            extras.append((position, old))
            continue
        if len(matches) != 1 or matches[0] in origins:
            raise HTTPException(502, f"大纲修订无法唯一对应原稿第 {position} 项与计划单元，请重试")
        origins[matches[0]] = position

    # An unmatched row is removable only after accounting for the entire plan.
    goals = {goal.id for goal in state.teaching_spec.goals}
    for position, old in extras:
        if (len(origins) != len(units) or position not in state.review.affected_units
                or old.unit_index in origins or goals.intersection(old.goal_ids)
                or _core(old).intersection(state.teaching_spec.course_order)):
            raise HTTPException(502, f"大纲修订无法唯一对应原稿第 {position} 项与计划单元，请重试")
    return [origins.get(n) for n in range(1, len(units) + 1)]


def _core(item):
    return {name.strip() for name in (*item.concepts, *item.topics) if name.strip()}


def _same_chapter(old, new):
    core = _core(old)
    if not core:
        return old.title == new.title and old.objective == new.objective
    return core <= _core(new) and (old.title == new.title or old.objective == new.objective)


def _custom_origins(state, items):
    """Identify chapters independently of their positions, then check the allowed edits."""
    review = state.review
    affected = set(review.affected_units)
    valid = _references(state)
    original = state.outline.lesson_flow
    gaps = {name.strip() for name in review.missing_topics if name.strip()}
    additions = gaps | {p.prerequisite for p in state.dependencies.prerequisites or () if p.kind != "optional"}
    for old in original:
        additions.difference_update(_core(old), old.prerequisites)

    retained = {}
    for n, old in enumerate(original, 1):
        if review.redundancy_found and n in affected and any(
            _core(old) == _core(other) and _same_chapter(old, other)
            and valid.intersection(old.evidence_ids).issubset(other.evidence_ids)
            for i, other in enumerate(original, 1) if i not in affected or i < n
        ):
            continue
        retained[n] = old

    origins = []
    for item in items:
        matches = [n for n, old in retained.items() if _same_chapter(old, item)]
        if matches:
            if len(matches) != 1 or matches[0] in origins:
                raise HTTPException(502, "大纲修订重复或无法唯一对应原章节，请重试")
            origins.append(matches[0])
        elif additions.intersection(_core(item)):
            additions.difference_update(_core(item))
            origins.append(None)
        else:
            raise HTTPException(502, "大纲修订新增无依据的章节或无法对应原章节，请重试")

    # Project out additions and approved deletions before comparing chapter order.
    order = [n for n in origins if n is not None]
    if len(order) != len(retained):
        raise HTTPException(502, "大纲修订遗漏原有章节，请重试")
    moved = {n for expected, n in zip(retained, order) if n != expected}
    if moved and (review.ordering_ok or not moved <= affected):
        raise HTTPException(502, "大纲修订改变了检查报告未指定的章节顺序，请重试")
    return origins


def _preserve_originals(state, items, origins):
    """Evidence follows the matched row, including when a chapter changes position."""
    original = state.outline.lesson_flow
    valid = _references(state)
    assigned = {ref for old in original for ref in old.evidence_ids if ref in valid}
    for n, (item, position) in enumerate(zip(items, origins, strict=True), 1):
        old = original[position - 1] if position is not None else None
        own = valid.intersection(old.evidence_ids) if old else set()
        if assigned.intersection(item.evidence_ids) != own:
            raise HTTPException(502, f"大纲修订第 {n} 项丢失或错用教材定位，请重试")
        if old is None:
            continue
        moved_intact = (position != n and old.unit_index == item.unit_index and old.goal_ids == item.goal_ids
                        and old.topics == item.topics and old.introduce_terms == item.introduce_terms
                        and old.prerequisites == item.prerequisites and old.evidence_ids == item.evidence_ids)
        if position not in state.review.affected_units or moved_intact:
            items[n - 1] = old.model_copy(deep=True)
    return items


def checked_revision(state: LectureState, candidate: TeachingOutline) -> TeachingOutline:
    original = state.outline
    if candidate.mapping_version < original.mapping_version:
        raise HTTPException(502, "大纲修订丢失计划映射，请重试")
    problem = next(_issues(state, candidate), None)
    if problem:
        raise HTTPException(502, f"大纲修订未通过检查，第 {problem[0]} 项：{problem[1]}")
    if original.mapping_version == 1 or (not state.review.repair_needed and candidate == original):
        return candidate

    units = state.teaching_spec.units
    origins = _planned_origins(state) if units else _custom_origins(state, candidate.lesson_flow)
    items = _preserve_originals(state, list(candidate.lesson_flow), origins)
    if not units:
        gaps = {name.strip() for name in state.review.missing_topics if name.strip()}
        for item in items:
            gaps.difference_update(_core(item), item.prerequisites)
        if gaps:
            raise HTTPException(502, "大纲修订仍缺少检查报告要求的概念，请重试")
    result = candidate.model_copy(update={"lesson_flow": items})
    if state.review.repair_needed and result == original:
        raise HTTPException(502, "大纲修订缺少有效的问题定位或未修改对应内容，请重试")
    if next(_issues(state, result), None):
        raise HTTPException(502, "保留原有章节后仍未满足大纲依赖，请重试")
    return result
