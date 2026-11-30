"""Bounded unit generation, deterministic checks, and semantic lecture acceptance."""
import logging
import re

from fastapi import HTTPException
from backend.core.interactive_guide import strip_interactive_blocks
from backend.core.structured_output import parse_output
from backend.teaching_templates.models import LectureReview

logger = logging.getLogger(__name__)


def character_count(markdown):
    # Count Chinese characters, Latin letters and digits in prose (excluding interactive widgets).
    text = strip_interactive_blocks(markdown)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return len(re.findall(r"[\u3400-\u9fffA-Za-z0-9]", text))


def terminology_issues(markdown, spec):
    # The fixed course title is a label; first-use rules apply to the teaching body.
    text = strip_interactive_blocks(markdown)
    text = re.sub(r"^# .*$", "", text, flags=re.M)
    text = re.sub(r"[*_`#]", "", text)
    aliases = {t.english: t for t in spec.terms}
    for term in spec.terms:
        if " / " in term.english:
            for alias in term.english.split(" / "):
                aliases[alias] = term
    if not aliases:
        return []
    names = sorted(aliases, key=len, reverse=True)
    pattern = r"(?<![A-Za-z])(?:" + "|".join(re.escape(n) for n in names) + r")(?![A-Za-z])"
    seen, issues = set(), []
    for match in re.finditer(pattern, text, flags=re.I):
        term = next(t for alias, t in aliases.items() if alias.lower() == match.group().lower())
        if term.english in seen:
            continue
        seen.add(term.english)
        expected = (re.escape(term.english) + r"\s*[（(]\s*" + re.escape(term.chinese)
                    + r"\s*[，,]\s*" + re.escape(term.japanese) + r"\s*[）)]\s*[：:]\s*\S")
        if not re.match(expected, text[match.start():], flags=re.I):
            issues.append(f"{term.english} 首次出现必须使用：{term.english}（{term.chinese}，{term.japanese}）：简短解释")
    return issues


def unit_issues(text, unit, index, previous, spec):
    count = character_count(text)
    issues = []
    if not unit.min_chars <= count <= unit.max_chars:
        issues.append(f"第 {index + 1} 单元正文字符数 {count}，要求 {unit.min_chars}～{unit.max_chars}；不要用重复内容或无关知识补字数")
    h1 = re.findall(r"^#\s+(.+)$", text, re.M)
    if index == 0 and h1 != [spec.title]:
        issues.append(f"第一单元必须且只能以课程一级标题 # {spec.title} 开始")
    if index > 0 and h1:
        issues.append("后续单元使用二级及以下标题，不重复课程一级标题")
    if not re.search(r"^#{1,3}\s+", text, re.M):
        issues.append("缺少 Markdown 教学标题")
    previous_issues = set(terminology_issues("\n\n".join(previous), spec)) if previous else set()
    combined = "\n\n".join([*previous, text])
    issues.extend(issue for issue in terminology_issues(combined, spec) if issue not in previous_issues)
    for english in unit.introduce_terms:
        term = next(t for t in spec.terms if t.english == english)
        if english not in combined:
            issues.append(f"本单元缺少术语 {term.english}")
    return issues


def deterministic_issues(markdown, spec):
    issues = []
    count = character_count(markdown)
    if not spec.min_chars <= count <= spec.max_chars:
        issues.append(f"讲义字符数 {count} 未达到模板要求 {spec.min_chars}～{spec.max_chars}")
    issues.extend(terminology_issues(markdown, spec))
    return issues


async def write_course(flow):
    state, runner = flow.state, flow._runner
    spec = state.teaching_spec

    async def generate(index, feedback=None):
        unit = spec.units[index]
        context = {
            "original_request": state.user_request,
            "teaching_spec": spec.model_dump(),
            "request": state.request.model_dump(),
            "outline": state.repaired_outline.model_dump(),
            "material": state.material.model_dump(),
            "pdf_source": state.pdf_content if state.pdf_path else "未上传课件；明确标注自拟示例，不可声称来自课件。",
            "unit_index": index + 1,
            "unit_count": len(spec.units),
            "unit": unit.model_dump(),
            "previous_lecture": "\n\n".join(state.lecture_parts[:index]),
            "repair_feedback": feedback or [],
            "writing_instruction": (
                "只输出本教学单元的完整 Markdown 正文，不输出计划或验收声明。严格按 unit.topics 的顺序授课，"
                "覆盖 unit.goal_ids；按 unit 的字符预算写足内容。第一单元以指定课程一级标题开始，"
                "其他单元用二级标题。第一次使用术语之前给出指定英中日定义，章节标题也算首次出现（课程总标题除外）；"
                "后续统一英文。延续已生成单元的例子和记号，不重讲其他单元。每个概念体现真实问题、"
                "适用前提、操作或推理过程、结果意义及与其他概念的关系。"
                "数据/算法操作追踪输入条件输出，其他主题使用适合学科的案例与证据。"
                "按选定教学规范授课，不把数据库运算或 Relation 强加到其他主题。"
                "缺失/不可读的课件表格不可补造为原表格。"
                "可按需嵌入 interactive-block 或 interactive-visual 增强直观理解（交互代码块不计入字数预算，也不触发术语首现校验）。"
            ),
        }
        result = await runner.arun("write-lecture", state.model_dump(), context=context)
        if not isinstance(result, str) or not result.strip():
            raise HTTPException(502, "教学单元返回为空")
        return result.strip()

    async def accepted_unit(index, feedback=None):
        text = await generate(index, feedback)
        issues = unit_issues(text, spec.units[index], index, state.lecture_parts[:index], spec)
        if issues and state.pending_unit_repair != index:
            # Record the repair admission before its model call: recovery cannot repeat repair loops.
            state.pending_unit_repair = index
            flow.save_partial()
            try:
                text = await generate(index, [*(feedback or []), *issues])
            except HTTPException as exc:
                if exc.status_code != 502:
                    raise
                logger.warning("第 %d 单元修复返回异常，保留修复前内容：%s", index + 1, exc.detail)
            issues = unit_issues(text, spec.units[index], index, state.lecture_parts[:index], spec)
        if issues:
            logger.warning("第 %d 单元检查未达标，保留最后一次生成内容：%s", index + 1, "；".join(issues[:3]))
        state.pending_unit_repair = None
        return text

    for index in range(len(state.lecture_parts), len(spec.units)):
        state.lecture_parts.append(await accepted_unit(index))
        flow.save_partial()

    async def audit():
        if state.lecture_audits >= 2:
            return state.lecture_review
        markdown = "\n\n".join(state.lecture_parts)
        det_issues = deterministic_issues(markdown, spec)
        try:
            result = await runner.arun("review-teaching-course" if spec.adaptive else "review-lecture", state.model_dump(), context={
                "lecture": markdown, "teaching_spec": spec.model_dump(),
                "units": [u.model_dump() for u in spec.units],
                "pdf_source": state.pdf_content if state.pdf_path else "没有上传 PDF。",
            }, schema=LectureReview)
            review = parse_output(result, LectureReview)
        except (ValueError, HTTPException) as exc:
            if isinstance(exc, HTTPException) and exc.status_code != 502:
                raise
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            logger.warning("讲义审核输出异常，直接保留最后一次生成内容：%s", detail)
            review = LectureReview(
                coverage_ok=False, scope_ok=False, examples_ok=False, coherence_ok=False,
                issues=[f"讲义审核异常：{detail}", *det_issues],
            )
            state.lecture_review = review
            state.lecture_audits = 2
            flow.save_partial()
            return review
        valid_goal_ids = {g.id for g in spec.goals}
        invalid_goals = [gid for gid in review.missing_goal_ids if gid not in valid_goal_ids]
        invalid_units = [i for i in review.affected_units if i < 1 or i > len(spec.units)]
        if invalid_goals or invalid_units:
            logger.warning("讲义审核返回了无效目标或单元编号，已忽略无效项：goals=%s, units=%s", invalid_goals, invalid_units)
            review.missing_goal_ids = [gid for gid in review.missing_goal_ids if gid in valid_goal_ids]
            review.affected_units = [i for i in review.affected_units if 1 <= i <= len(spec.units)]
        if det_issues:
            review.issues.extend(det_issues)
        state.lecture_review = review
        state.lecture_audits += 1
        flow.save_partial()
        return review

    review = state.lecture_review or await audit()
    markdown = "\n\n".join(state.lecture_parts)
    det_issues = set(deterministic_issues(markdown, spec))
    semantic_issues = [issue for issue in review.issues if issue not in det_issues]
    needs_semantic_repair = (
        not all((review.coverage_ok, review.scope_ok, review.examples_ok, review.coherence_ok))
        or bool(review.missing_goal_ids)
        or bool(semantic_issues)
    )
    if needs_semantic_repair and state.lecture_audits < 2:
        indexes = [i - 1 for i in review.affected_units] or list(range(len(spec.units)))
        for index in dict.fromkeys(indexes):
            if index in state.repaired_units:
                continue
            state.lecture_parts[index] = await accepted_unit(index, [*review.issues, *review.missing_goal_ids])
            state.repaired_units.append(index)
            flow.save_partial()
        review = await audit()
    if not review.passed:
        logger.warning(
            "讲义未完全通过教学验收，直接输出最后一次生成内容：%s",
            "；".join(review.issues or review.missing_goal_ids or ["目标、范围、例子或衔接不合格"]),
        )
    return "\n\n".join(state.lecture_parts)
