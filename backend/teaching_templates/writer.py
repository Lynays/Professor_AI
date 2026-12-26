"""Bounded unit generation, deterministic checks, and semantic lecture acceptance."""
from dataclasses import dataclass
from json import JSONDecodeError
import logging
import math
import re

from crewai.utilities.converter import ConverterError
from crewai.utilities.exceptions.context_window_exceeding_exception import LLMContextLengthExceededError
from fastapi import HTTPException
from httpx import TransportError
from openai import APIError, ContentFilterFinishReasonError, LengthFinishReasonError
from pydantic import ValidationError
from backend.core.interactive_guide import strip_interactive_blocks
from backend.core.model_manager import ModelProviderError
from backend.core.structured_output import StructuredOutputError, parse_output
from backend.teaching_templates.models import LectureReview, UNIT_PASS_SCORE
from backend.workflows.models import REVIEW_FAILURE_PREFIX

logger = logging.getLogger(__name__)

UNIT_PASS_THRESHOLD = 0.88
UNIT_WEIGHTS = {
    "chars": 0.40,
    "term_coverage": 0.25,
    "term_format": 0.20,
    "structure": 0.15,
}


@dataclass(frozen=True)
class UnitEvaluation:
    """Weighted deterministic quality evaluation for a single teaching unit."""

    score: float
    issues: list[str]
    breakdown: dict[str, float]

    @property
    def passed(self) -> bool:
        return self.score >= UNIT_PASS_THRESHOLD


def character_count(markdown):
    # Count Chinese characters, Latin letters and digits in prose (excluding interactive widgets).
    text = strip_interactive_blocks(markdown)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return len(re.findall(r"[\u3400-\u9fffA-Za-z0-9]", text))


def terminology_report(markdown, spec) -> tuple[set[str], dict[str, str]]:
    """返回 (正文中出现过的课程术语集合, {首次出现格式不合规术语: 提示信息})。"""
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
        return set(), {}
    names = sorted(aliases, key=len, reverse=True)
    pattern = r"(?<![A-Za-z])(?:" + "|".join(re.escape(n) for n in names) + r")(?![A-Za-z])"
    seen: set[str] = set()
    failed: dict[str, str] = {}
    for match in re.finditer(pattern, text, flags=re.I):
        term = next(t for alias, t in aliases.items() if alias.lower() == match.group().lower())
        if term.english in seen:
            continue
        seen.add(term.english)
        expected = (re.escape(term.english) + r"\s*[（(]\s*" + re.escape(term.chinese)
                    + r"\s*[，,]\s*" + re.escape(term.japanese) + r"\s*[）)]\s*[：:]\s*\S")
        if not re.match(expected, text[match.start():], flags=re.I):
            failed[term.english] = f"{term.english} 首次出现必须使用：{term.english}（{term.chinese}，{term.japanese}）：简短解释"
    return seen, failed


def terminology_issues(markdown, spec):
    return list(terminology_report(markdown, spec)[1].values())


def evaluate_unit(text, unit, index, previous, spec) -> UnitEvaluation:
    """Compute weighted deterministic compliance score (0..1) and issues for one unit."""
    count = character_count(text)
    issues = []
    if unit.min_chars <= count <= unit.max_chars:
        chars_score = 1.0
    else:
        issues.append(f"第 {index + 1} 单元正文字符数 {count}，要求 {unit.min_chars}～{unit.max_chars}；不要用重复内容或无关知识补字数")
        if count < unit.min_chars:
            chars_score = max(0.0, count / unit.min_chars) if unit.min_chars > 0 else 1.0
        else:
            chars_score = max(0.0, unit.max_chars / count) if count > 0 else 0.0

    clean_text = strip_interactive_blocks(text)
    h1 = [title.strip() for title in re.findall(r"^#\s+(.+)$", clean_text, re.M)]
    expected_title = spec.title.strip()
    h1_ok = (index == 0 and h1 == [expected_title]) or (index > 0 and not h1)
    if index == 0 and h1 != [expected_title]:
        issues.append(f"第一单元必须且只能以课程一级标题 # {spec.title} 开始")
    if index > 0 and h1:
        issues.append("后续单元使用二级及以下标题，不重复课程一级标题")
    has_heading = bool(re.search(r"^#{1,3}\s+", clean_text, re.M))
    if not has_heading:
        issues.append("缺少 Markdown 教学标题")
    structure_score = (int(h1_ok) + int(has_heading)) / 2

    prev_seen, _ = terminology_report("\n\n".join(previous), spec) if previous else (set(), {})
    combined = "\n\n".join([*previous, text])
    comb_seen, comb_failed = terminology_report(combined, spec)
    new_terms = comb_seen - prev_seen
    new_failed = {t: msg for t, msg in comb_failed.items() if t in new_terms}
    issues.extend(new_failed.values())
    term_format_score = (len(new_terms) - len(new_failed)) / len(new_terms) if new_terms else 1.0

    missing_count = 0
    for english in unit.introduce_terms:
        term = next((t for t in spec.terms if t.english == english), None)
        covered = english in comb_seen if term is not None else english in combined
        if not covered:
            missing_count += 1
            issues.append(f"本单元缺少术语 {term.english if term else english}")
    term_coverage_score = (
        (len(unit.introduce_terms) - missing_count) / len(unit.introduce_terms)
        if unit.introduce_terms else 1.0
    )

    breakdown = {
        "chars": chars_score,
        "term_coverage": term_coverage_score,
        "term_format": term_format_score,
        "structure": structure_score,
    }
    score = round(sum(UNIT_WEIGHTS[name] * breakdown[name] for name in UNIT_WEIGHTS), 6)
    return UnitEvaluation(score=score, issues=issues, breakdown=breakdown)


def unit_issues(text, unit, index, previous, spec):
    return evaluate_unit(text, unit, index, previous, spec).issues


def deterministic_issues(parts, spec):
    """Collect deterministic issues only from units scoring below the 88% threshold."""
    if isinstance(parts, str):
        issues = []
        count = character_count(parts)
        if not spec.min_chars <= count <= spec.max_chars:
            issues.append(f"讲义字符数 {count} 未达到模板要求 {spec.min_chars}～{spec.max_chars}")
        issues.extend(terminology_issues(parts, spec))
        return issues
    issues = []
    for index, text in enumerate(parts):
        if index >= len(spec.units):
            break
        ev = evaluate_unit(text, spec.units[index], index, parts[:index], spec)
        if not ev.passed:
            issues.extend(ev.issues)
    return issues


def _has_valid_unit_scores(review, unit_count):
    return (
        bool(review.unit_scores)
        and len(review.unit_scores) == unit_count
        and all(math.isfinite(score) for score in review.unit_scores)
    )


def _review_targets(review, spec):
    # affected_units is a summary. Require a low score, missing goal or
    # located blocker before spending a unit's repair budget.
    targets = {i for i, score in enumerate(review.unit_scores) if score < UNIT_PASS_SCORE}
    missing = set(review.missing_goal_ids)
    for item in review.findings:
        if item.blocking:
            targets.add(item.unit - 1)
        if item.category == "missing_goal":
            missing.add(item.goal_id)
    targets.update(i for i, unit in enumerate(spec.units) if missing.intersection(unit.goal_ids))
    return sorted(targets)


def _semantic_failing_indexes(review, parts, spec):
    if review.review_version == 2:
        return _review_targets(review, spec)

    # Preserve the original score-first repair policy for stored v1 reports.
    if _has_valid_unit_scores(review, len(spec.units)):
        return [i for i, score in enumerate(review.unit_scores) if score < UNIT_PASS_SCORE]
    det_issue_set = set(deterministic_issues(parts, spec))
    semantic_issues = [issue for issue in review.issues if issue not in det_issue_set]
    needs_semantic_repair = (
        not all((review.coverage_ok, review.scope_ok, review.examples_ok, review.coherence_ok))
        or bool(review.missing_goal_ids)
        or bool(semantic_issues)
    )
    if not needs_semantic_repair:
        return []
    if review.affected_units:
        return list(dict.fromkeys(i - 1 for i in review.affected_units))
    if (
        review.missing_goal_ids
        and review.scope_ok
        and review.examples_ok
        and review.coherence_ok
        and not semantic_issues
    ):
        missing = set(review.missing_goal_ids)
        targeted = []
        for i, unit in enumerate(spec.units):
            if not unit.goal_ids:
                continue
            covered = sum(1 for gid in unit.goal_ids if gid not in missing)
            if covered / len(unit.goal_ids) < UNIT_PASS_THRESHOLD:
                targeted.append(i)
        return targeted
    return list(range(len(spec.units)))


class _ReviewFailure(Exception):
    """A recoverable failure after a complete draft exists."""


async def _review_call(request):
    """Normalize only model failures, never checkpoint or evaluation errors."""
    try:
        return await request
    except HTTPException as exc:
        if not isinstance(exc, ModelProviderError) and exc.status_code not in (502, 504):
            raise
    except (APIError, TransportError, ConnectionError, TimeoutError, LLMContextLengthExceededError,
            ContentFilterFinishReasonError, LengthFinishReasonError, ConverterError, JSONDecodeError):
        pass
    except ValidationError as exc:
        if exc.title != LectureReview.__name__:
            raise
    except ValueError as exc:
        # CrewAI 1.14.7 wraps SDK 404s and uses a plain ValueError for empty replies.
        empty_reply = exc.args == ("Invalid response from LLM call - None or empty.",)
        if not empty_reply and not isinstance(exc.__cause__, APIError):
            raise
    # SDK exception messages can include response bodies or credentials.
    raise _ReviewFailure("模型调用失败或返回内容无效") from None


def _validate_review(review, spec):
    count = len(spec.units)
    goals = {goal.id for goal in spec.goals}
    if review.review_version != 2 or not _has_valid_unit_scores(review, count):
        raise _ReviewFailure("终审版本或单元分数无效")
    if not goals.issuperset(review.missing_goal_ids) or any(
        not 1 <= unit <= count for unit in review.affected_units
    ):
        raise _ReviewFailure("终审目标或单元编号无效")
    for item in review.findings:
        if item.unit > count or (item.goal_id is not None and item.goal_id not in goals):
            raise _ReviewFailure("终审问题定位无效")
        if item.category == "missing_goal" and item.goal_id not in spec.units[item.unit - 1].goal_ids:
            raise _ReviewFailure("缺失目标与教学单元不符")
    if not review.passed and not _review_targets(review, spec):
        raise _ReviewFailure("终审结论冲突，无法确定问题严重程度或修订位置")


def _incomplete_review(reason, parts, spec):
    return LectureReview(
        coverage_ok=False, scope_ok=False, examples_ok=False, coherence_ok=False,
        issues=[f"{REVIEW_FAILURE_PREFIX}{reason}", *deterministic_issues(parts, spec)],
    )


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
        request = runner.arun("write-lecture", state.model_dump(), context=context)
        revising = state.lecture_review is not None
        result = await _review_call(request) if revising else await request
        if not isinstance(result, str) or not result.strip():
            if revising:
                raise _ReviewFailure("教学单元返回为空")
            raise HTTPException(502, "教学单元返回为空")
        return result.strip()

    async def accepted_unit(index, feedback=None):
        v1 = await generate(index, feedback)
        ev1 = evaluate_unit(v1, spec.units[index], index, state.lecture_parts[:index], spec)
        if ev1.passed:
            if ev1.issues:
                logger.info(
                    "第 %d 单元规则得分 %.1f%%（>= %.0f%%），放行；轻微偏差：%s",
                    index + 1, ev1.score * 100, UNIT_PASS_SCORE, "；".join(ev1.issues[:3]),
                )
            state.pending_unit_repair = None
            return v1
        if state.pending_unit_repair == index:
            logger.warning(
                "第 %d 单元规则得分 %.1f%% 未达 %.0f%%，已用完修复额度，保留当前生成内容：%s",
                index + 1, ev1.score * 100, UNIT_PASS_SCORE, "；".join(ev1.issues[:3]),
            )
            state.pending_unit_repair = None
            return v1
        # Record the repair admission before its model call: recovery cannot repeat repair loops.
        state.pending_unit_repair = index
        flow.save_partial()
        try:
            v2 = await generate(index, [*(feedback or []), *ev1.issues])
        except HTTPException as exc:
            if exc.status_code != 502:
                raise
            logger.warning("第 %d 单元修复返回异常，保留修复前内容（得分 %.1f%%）：%s",
                           index + 1, ev1.score * 100, exc.detail)
            state.pending_unit_repair = None
            return v1
        ev2 = evaluate_unit(v2, spec.units[index], index, state.lecture_parts[:index], spec)
        if ev2.score >= ev1.score:
            chosen_text, chosen_ev = v2, ev2
        else:
            logger.warning(
                "第 %d 单元修复后得分下降（%.1f%% -> %.1f%%），保留修复前更高分版本",
                index + 1, ev1.score * 100, ev2.score * 100,
            )
            chosen_text, chosen_ev = v1, ev1
        if not chosen_ev.passed:
            logger.warning(
                "第 %d 单元最终规则得分 %.1f%% 未达 %.0f%%，保留最高分版本：%s",
                index + 1, chosen_ev.score * 100, UNIT_PASS_SCORE, "；".join(chosen_ev.issues[:3]),
            )
        state.pending_unit_repair = None
        return chosen_text

    for index in range(len(state.lecture_parts), len(spec.units)):
        state.lecture_parts.append(await accepted_unit(index))
        flow.save_partial()

    async def audit():
        if state.lecture_audits >= 2:
            return state.lecture_review
        markdown = "\n\n".join(state.lecture_parts)
        unit_count = len(spec.units)
        try:
            request = runner.arun("review-teaching-course" if spec.adaptive else "review-lecture", state.model_dump(), context={
                "lecture": markdown, "teaching_spec": spec.model_dump(),
                "units": [u.model_dump() for u in spec.units],
                "pdf_source": state.pdf_content if state.pdf_path else "没有上传 PDF。",
                "review_instruction": (
                    f"使用 review_version=2。按单元顺序给出 {unit_count} 个 0～100 的 unit_scores。"
                    f"通过须每项至少 {UNIT_PASS_SCORE:g} 分、四项 *_ok 均为 true，且无缺失目标、阻断问题或未核实事项。"
                    "不论分数，事实错误、来源错误、必要目标遗漏均为 blocking，缺失目标用真实 ID 列入 missing_goal_ids。"
                    "在 findings 逐项列出单元号、严重程度、类别、关联目标 ID（无则 null）、位置、依据和修复要求。"
                    "仅轻微措辞或小幅长度偏差可记为 minor（wording 或 length），只写入 findings，不影响达标。"
                    "issues 只列阻断或无法核实的问题。affected_units 列出低分、目标遗漏或 blocking 涉及的单元"
                    f"（1～{unit_count}），不得因高分忽略问题。通过时 issues、missing_goal_ids、affected_units 均为空。"
                ),
            }, schema=LectureReview)
            review = parse_output(await _review_call(request), LectureReview)
            _validate_review(review, spec)
        except (_ReviewFailure, StructuredOutputError) as exc:
            detail = exc.detail if isinstance(exc, StructuredOutputError) else str(exc)
            logger.warning("讲义审核输出异常，直接保留最后一次生成内容：%s", detail)
            review = _incomplete_review(detail, state.lecture_parts, spec)
            state.lecture_audits = 2
            state.review_incomplete = True
        else:
            review.issues.extend(
                f"第 {item.unit} 单元 {item.location}：{item.evidence}；{item.repair}"
                for item in review.findings if item.blocking
            )
            review.issues.extend(deterministic_issues(state.lecture_parts, spec))
            state.lecture_audits += 1
            state.review_incomplete = False
        return review

    if state.lecture_review is None:
        state.lecture_review = await audit()
        flow.save_partial()
    review = state.lecture_review
    failing_indexes = _semantic_failing_indexes(review, state.lecture_parts, spec)
    if failing_indexes and state.lecture_audits < 2:
        previous_parts = list(state.lecture_parts)
        previous_review = review
        resumed_repair = bool(state.repaired_units)
        previous_det_scores = {
            index: evaluate_unit(previous_parts[index], spec.units[index], index, previous_parts[:index], spec).score
            for index in failing_indexes
        }
        repaired_now = []
        for index in failing_indexes:
            if index in state.repaired_units:
                continue
            try:
                state.lecture_parts[index] = await accepted_unit(index, [*review.issues, *review.missing_goal_ids])
            except _ReviewFailure as exc:
                logger.warning("第 %d 单元终审修订失败，保留修订前正文：%s", index + 1, exc)
                state.lecture_parts = previous_parts
                state.repaired_units = [i for i in state.repaired_units if i not in repaired_now]
                state.pending_unit_repair = None
                state.lecture_audits = 2  # Seal this checkpoint against another repair on resume.
                if resumed_repair:
                    # Earlier edits survived a restart. The first review no longer describes this draft.
                    state.lecture_review = _incomplete_review("修订中断，保留的正文未经复审", previous_parts, spec)
                    state.review_incomplete = True
                flow.save_partial()
                return "\n\n".join(previous_parts)
            state.repaired_units.append(index)
            repaired_now.append(index)
            flow.save_partial()
        new_review = await audit()
        rolled_back = False
        both_scored = (
            _has_valid_unit_scores(previous_review, len(spec.units))
            and _has_valid_unit_scores(new_review, len(spec.units))
        )
        # A verified fix for a blocker takes precedence over its old high score.
        for index in repaired_now if not new_review.passed else ():
            if both_scored:
                if new_review.unit_scores[index] < previous_review.unit_scores[index]:
                    logger.warning(
                        "第 %d 单元语义修复后得分下降（%.1f -> %.1f），回滚保留更高分版本",
                        index + 1, previous_review.unit_scores[index], new_review.unit_scores[index],
                    )
                    state.lecture_parts[index] = previous_parts[index]
                    rolled_back = True
            else:
                new_det_score = evaluate_unit(
                    state.lecture_parts[index], spec.units[index], index, state.lecture_parts[:index], spec
                ).score
                if new_det_score < previous_det_scores[index]:
                    logger.warning(
                        "第 %d 单元修复后复审仍未通过且规则得分下降（%.1f%% -> %.1f%%），回滚保留更高分版本",
                        index + 1, previous_det_scores[index] * 100, new_det_score * 100,
                    )
                    state.lecture_parts[index] = previous_parts[index]
                    rolled_back = True
        if rolled_back:
            if not resumed_repair and state.lecture_parts == previous_parts and not state.review_incomplete:
                new_review = previous_review
            else:
                new_review = _incomplete_review("回滚后的正文未经完整复审", state.lecture_parts, spec)
                state.review_incomplete = True
        # Checkpoint the final text and its report together, never a discarded draft.
        state.lecture_review = new_review
        flow.save_partial()
        review = new_review
    if not review.passed:
        logger.warning(
            "讲义未完全通过教学验收，直接输出最后一次生成内容：%s",
            "；".join(review.issues or review.missing_goal_ids or ["目标、范围、例子或衔接不合格"]),
        )
    return "\n\n".join(state.lecture_parts)
