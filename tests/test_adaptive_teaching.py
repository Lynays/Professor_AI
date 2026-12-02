"""Subject adaptation, optional custom prompts, plan recovery and source boundaries."""
import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi import HTTPException
from test_phase1 import system, practice_output
from test_teaching_templates import TemplateRunner, sample_unit
from backend.database.models import Lecture, StudentProfile
from backend.runtime.agent_manager import AgentManager
from backend.runtime.task_store import TaskStore
from backend.services.lecture_service import _initial_lecture_title
from backend.teaching_templates.models import CoursePlan, TeachingSpec
from backend.teaching_templates.registry import PREFIX, course_prompt, course_spec, resolve_request
from backend.teaching_templates.planner import fill_style
from backend.teaching_templates.writer import character_count
from backend.workflows.lecture_flow import LectureFlow
from backend.workflows.models import STEPS, LectureState

SUBJECTS = {
    'SQL 查询基础': ('Structured Query Language / SQL', '结构化查询语言', '構造化問い合わせ言語',
                  ['查询目标与数据表', '筛选与表达式', '排序与分组', '多表连接', '组合查询', '完整查询与易混点']),
    '微积分入门': ('Derivative', '导数', '微分係数',
                  ['变化率问题', '极限的直观含义', '导数的定义', '求导与应用', '积分与累积', '微分和积分的联系']),
    '文艺复兴历史': ('Renaissance', '文艺复兴', 'ルネサンス',
                  ['时代背景与问题', '城市与社会', '人文主义', '艺术与思想', '传播与影响', '史料分析与比较']),
}


def selection(topic):
    return PREFIX + json.dumps({'template_id': 'universal-teaching', 'template_version': 1, 'request': topic}, ensure_ascii=False)


def subject_plan(topic):
    english, chinese, japanese, topics = SUBJECTS[topic]
    return {'title': topic, 'role': '本次学科的本科教学教授', 'student': '第一次系统学习本课主题，需要解释基础概念。',
            'course_basis': '根据输入主题确定入门范围；有教材时遵循教材，无教材使用自拟案例。',
            'goals': [{'id': f'G{i+1:02}', 'text': '解释'+t} for i, t in enumerate(topics)],
            'course_order': topics,
            'terms': [{'english': english, 'chinese': chinese, 'japanese': japanese, 'explanation': '本课核心专业概念。'}],
            'units': [{'title': t, 'topics': [t], 'goal_ids': [f'G{i+1:02}'], 'introduce_terms': [english] if i==0 else []}
                      for i, t in enumerate(topics)]}


class AdaptiveRunner(TemplateRunner):
    def __init__(self, topic, *, invalid_plans=0, interrupt=False):
        self.topic = topic
        self.style = resolve_request(selection(topic))
        self.plan = subject_plan(topic)
        super().__init__(fill_style(self.style, CoursePlan.model_validate(self.plan)))
        self.planned, self.invalid_plans, self.interrupt = [], invalid_plans, interrupt

    async def arun(self, name, inputs, context=None, schema=None):
        if name == 'plan-teaching-course':
            self.planned.append((inputs, context))
            if self.interrupt:
                raise RuntimeError('simulate process interruption')
            plan = deepcopy(self.plan)
            if len(self.planned) <= self.invalid_plans:
                plan['units'][0]['goal_ids'] = ['UNKNOWN']
            return plan
        if name == 'understand-request':
            value = await super().arun(name, inputs, context, schema)
            return {**value, 'topic': self.topic}
        if name == 'build-outline':
            self.calls.append((name, inputs, context))
            return {'lesson_flow': [{'title': t, 'objective': '理解'+t, 'concepts': [t]} for t in self.plan['course_order']]}
        if name == 'review-teaching-course':
            return await super().arun('review-lecture', inputs, context, schema)
        return await super().arun(name, inputs, context, schema)


def run(runner, snapshots=None, pdf=False):
    flow = LectureFlow.build(runner=runner).restore(checkpoint=snapshots.append if snapshots is not None else None)
    flow.kickoff(inputs={'user_request': runner.topic, 'teaching_spec': runner.style.model_dump(),
        'student_profile': '{}', 'pdf_path': 'topic.pdf' if pdf else '',
        'pdf_content': '[Page 1]\nSource topic\n[Source tables, verbatim cells]\n[[["x", "y"], ["1", "2"]]]' if pdf else ''})
    return flow


@pytest.mark.parametrize('topic', SUBJECTS)
def test_topic_fills_selected_style_without_relation_algebra_requirements(topic):
    runner = AdaptiveRunner(topic)
    flow = run(runner)
    spec = flow.state.teaching_spec
    assert spec.adaptive and spec.resolved and spec.title == topic
    assert spec.method == runner.style.method and spec.classroom_style == runner.style.classroom_style
    assert spec.course_order == runner.plan['course_order'] and len(spec.units) == 6
    assert spec.terms[0].english == SUBJECTS[topic][0]
    assert '扩展 SQL 语法' not in spec.avoid
    assert 'Projection' not in [t.english for t in spec.terms]
    assert flow.state.completed == list(STEPS)
    assert 10000 <= character_count(flow.state.markdown) <= 14000
    assert len(runner.planned) == 1 and len(runner.written) == 6
    assert course_spec(course_prompt(spec)) == spec
    assert all(c[1]['teaching_spec']['title'] == topic for c in runner.calls if c[0] != 'understand-request')


def test_custom_prompt_stays_plain_and_old_course_snapshot_stays_fixed():
    prompt = '请用英文，面向高中生，用500字解释概率。'
    spec = resolve_request(prompt)
    assert not spec.adaptive and spec.id == 'custom' and spec.raw_request == prompt
    assert course_prompt(spec) == prompt and course_spec(prompt) == spec
    legacy = resolve_request(PREFIX+json.dumps({'template_id':'relational-algebra','template_version':1,'request':''}))
    assert len(legacy.goals) == 26 and not legacy.adaptive
    old = legacy.model_dump(); old.pop('adaptive'); old.pop('resolved')
    assert TeachingSpec.model_validate(old).title == legacy.title


@pytest.mark.parametrize('topic', ['', '   '])
def test_selected_template_requires_topic(system, topic):
    client, sessions, _ = system
    assert client.post('/api/lecture', data={'prompt': selection(topic), 'model':'test', 'local':'true'}).status_code == 422
    with sessions() as db: assert db.query(Lecture).count() == 0


def test_pdf_and_original_topic_are_present_in_planning_context():
    runner = AdaptiveRunner('SQL 查询基础')
    run(runner, pdf=True)
    inputs, context = runner.planned[0]
    assert context['original_request'] == runner.topic
    assert '[Page 1]' in context['pdf_source'] and '"1", "2"' in context['pdf_source']
    assert context['teaching_style']['method'] == runner.style.method
    assert inputs['planning_attempts'] == 1


def test_plan_checkpoint_resumes_without_replanning_accepted_subject():
    snapshots = []
    first = AdaptiveRunner('微积分入门')
    run(first, snapshots)
    checkpoint = next(s for s in snapshots if s['teaching_spec']['resolved'] and len(s['completed']) == 2)
    resumed = AdaptiveRunner('微积分入门')
    flow = LectureFlow.build(runner=resumed).restore(checkpoint)
    flow.kickoff()
    assert resumed.planned == [] and flow.state.teaching_spec.title == '微积分入门'
    partial = next(s for s in snapshots if len(s['lecture_parts']) == 2)
    restored = AdaptiveRunner('微积分入门')
    LectureFlow.build(runner=restored).restore(partial).kickoff()
    assert restored.planned == [] and [i for i,_ in restored.written] == [2,3,4,5]


def test_invalid_plan_one_repair_and_persisted_attempt_limit():
    recovered = AdaptiveRunner('SQL 查询基础', invalid_plans=1)
    run(recovered)
    assert len(recovered.planned) == 2 and recovered.planned[1][1]['validation_feedback']
    bad = AdaptiveRunner('SQL 查询基础', invalid_plans=99)
    flow = LectureFlow.build(runner=bad)
    with pytest.raises(HTTPException, match='主题课程规划'):
        flow.kickoff(inputs={'user_request': bad.topic, 'teaching_spec': bad.style.model_dump()})
    assert not bad.written and flow.state.planning_attempts == 2
    resumed = AdaptiveRunner('SQL 查询基础')
    with pytest.raises(HTTPException): LectureFlow.build(runner=resumed).restore(flow.state.model_dump()).kickoff()
    assert not resumed.planned


def test_malformed_plan_gets_one_correction_and_generates_six_units(monkeypatch):
    runner = AdaptiveRunner('SQL 查询基础')
    arun = runner.arun

    async def missing_units_once(name, inputs, context=None, schema=None):
        result = await arun(name, inputs, context, schema)
        if name == 'plan-teaching-course' and len(runner.planned) == 1:
            del result['units']
        return result

    monkeypatch.setattr(runner, 'arun', missing_units_once)
    flow = run(runner)
    assert len(runner.planned) == 2 and runner.planned[1][1]['validation_feedback']
    assert flow.state.teaching_spec.resolved and flow.state.completed == list(STEPS)
    assert len(runner.written) == 6


def test_interrupted_plan_keeps_admission_and_resumes_once():
    snapshots=[]; runner=AdaptiveRunner('文艺复兴历史', interrupt=True)
    flow=LectureFlow.build(runner=runner).restore(checkpoint=snapshots.append)
    with pytest.raises(RuntimeError):
        flow.kickoff(inputs={'user_request':runner.topic,'teaching_spec':runner.style.model_dump()})
    assert snapshots[-1]['planning_attempts'] == 1
    resumed=AdaptiveRunner('文艺复兴历史')
    restored=LectureFlow.build(runner=resumed).restore(snapshots[-1]); restored.kickoff()
    assert len(resumed.planned)==1 and restored.state.planning_attempts==2


def test_initial_course_title_uses_decoded_template_topic_after_planning_failure(system,monkeypatch):
    client,sessions,_=system
    runner=AdaptiveRunner('SQL 查询基础',invalid_plans=99)
    monkeypatch.setattr(AgentManager,'lecture',lambda task_callback=None:LectureFlow.build(runner=runner,task_callback=task_callback))
    task=client.post('/api/lecture',data={'prompt':selection(runner.topic),'model':'test','local':'true'}).json()['task_id']
    assert '主题课程规划未通过检查' in client.get(f'/api/lecture/stream/{task}').text
    with sessions() as db:
        lecture=db.query(Lecture).one()
        assert lecture.status=='failed' and lecture.title=='SQL 查询基础'
        assert '[PROFESSORAI_TEACHING_TEMPLATE_V1]' not in lecture.title


def test_initial_course_title_handles_custom_and_missing_topics():
    assert _initial_lecture_title(resolve_request('Role: professor\nStudent: beginner'), '')=='自定义课程'
    assert _initial_lecture_title(resolve_request('Course title: Algebra\nRole: professor'), '')=='Algebra'
    assert _initial_lecture_title(resolve_request('   '), '')=='正在规划课程'


@pytest.mark.parametrize('kind', ['missing-goal','wrong-order','unknown-term','duplicate-term'])
def test_course_plan_rejects_inconsistent_goal_order_or_glossary(kind):
    style=resolve_request(selection('SQL 查询基础')); plan=subject_plan('SQL 查询基础')
    if kind=='missing-goal': plan['units'][0]['goal_ids']=['UNKNOWN']
    if kind=='wrong-order': plan['course_order']=list(reversed(plan['course_order']))
    if kind=='unknown-term': plan['units'][0]['introduce_terms']=['Projection']
    if kind=='duplicate-term': plan['units'][1]['introduce_terms']=plan['units'][0]['introduce_terms']
    with pytest.raises(ValueError): fill_style(style,CoursePlan.model_validate(plan))


def test_adaptive_api_freezes_final_topic_plan_for_qa_practice_grading(system,monkeypatch):
    client,sessions,_=system
    runner=AdaptiveRunner('SQL 查询基础')
    monkeypatch.setattr(AgentManager,'lecture',lambda task_callback=None:LectureFlow.build(runner=runner,task_callback=task_callback))
    task=client.post('/api/lecture',data={'prompt':selection(runner.topic).replace('\n','\r\n'),'model':'test','local':'true'}).json()['task_id']
    stream=client.get(f'/api/lecture/stream/{task}').text
    events=[json.loads(line[6:]) for line in stream.splitlines() if line.startswith('data: ')]
    assert [e['index'] for e in events if e['type']=='step']==list(range(7))
    assert events[-1]['type']=='result'
    lecture_id=events[-1]['data']['id']
    assert events[-1]['data']['title']==runner.topic
    frozen=TaskStore.for_sessions(sessions).get(task)['state']['teaching_spec']
    with sessions() as db:
        spec=course_spec(db.get(Lecture,lecture_id).prompt)
        assert spec.resolved and spec.model_dump()==frozen
        assert db.query(StudentProfile).count()==0
    captured=[]
    class Invocation:
        def __init__(self,kind): self.kind=kind
        def kickoff(self,inputs):
            captured.append(inputs['teaching_spec'])
            if self.kind=='qa': return '先解释 SQL 查询的目标。'
            if self.kind=='practice': return practice_output()
            return {'questions':[{'question_id':a['question_id'],'score':90,'explanation':'模拟'} for a in json.loads(inputs['student_answers'])]}
    monkeypatch.setattr(AgentManager,'qa',lambda:Invocation('qa'))
    monkeypatch.setattr(AgentManager,'practice',lambda:Invocation('practice'))
    monkeypatch.setattr(AgentManager,'evaluate',lambda:Invocation('grade'))
    assert client.post('/api/chat',json={'lecture_id':lecture_id,'question':'为什么'}).status_code==200
    practice=client.post('/api/practice/generate',json={'lecture_id':lecture_id}).json()
    assert client.post('/api/practice/submit',json={'practice_id':practice['practice_id'],'answers':[{'question_id':q['id'],'answer':'答案'} for q in practice['questions']]}).status_code==200
    assert len(captured)==3 and all(s==frozen for s in captured)


def test_unresolved_plan_cannot_be_checkpointed_as_completed():
    style=resolve_request(selection('微积分入门'))
    from test_agent_skills import completed_state
    state=completed_state();state['teaching_spec']=style.model_dump()
    with pytest.raises(ValueError): LectureState.model_validate(state)


@pytest.mark.parametrize('field', ['english', 'japanese', 'explanation'])
def test_blank_glossary_fields_are_not_accepted(field):
    plan=subject_plan('SQL 查询基础'); plan['terms'][0][field]='   '
    with pytest.raises(ValueError): CoursePlan.model_validate(plan)


def test_all_existing_markdown_remains_unchanged():
    from markdown_baselines import assert_historical_markdown
    root=Path(__file__).resolve().parents[1]
    manifest=json.loads((root/'docs/evidence/adaptive-teaching/markdown-baseline.json').read_text())
    assert_historical_markdown(root, manifest)
