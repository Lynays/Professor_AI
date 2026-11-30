"""Teaching contracts, long-unit recovery and API compatibility without paid models."""
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from test_phase1 import system, make_lecture, practice_output
from test_agent_skills import TeachingRunner
from backend.app import app
from backend.core.agent_factory import AgentFactory
from backend.runtime.agent_manager import AgentManager
from backend.runtime.agent_runtime import AgentRuntime
from backend.runtime.task_store import TaskStore
from backend.database.models import Lecture, Practice, StudentProfile
from backend.services.lecture_service import LectureService
from backend.teaching_templates.models import TeachingSpec
from backend.teaching_templates.registry import PREFIX, SNAPSHOT_PREFIX, resolve_request, course_prompt, course_spec
from backend.teaching_templates.writer import character_count, terminology_issues, unit_issues
from backend.workflows.lecture_flow import LectureFlow
from backend.workflows.models import LectureState, STEPS, STEP_LABELS


def selection(request='多解释为什么'):
    return PREFIX + json.dumps({'template_id':'relational-algebra','template_version':1,'request':request},ensure_ascii=False)


def sample_unit(spec, index):
    unit = spec.units[index]
    lines = [('# '+spec.title) if index == 0 else ('## '+unit.title), '以下为自拟示例。']
    for english in unit.introduce_terms:
        term = next(t for t in spec.terms if t.english == english)
        lines.append(f'**{term.english}（{term.chinese}，{term.japanese}）**：{term.explanation}')
    lines += ['### 输入与输出', '| ID | 值 |\n| --- | --- |\n| 1 | A |', '逐行检查输入、条件和结果。']
    text = '\n\n'.join(lines)
    # Filler intentionally tests deterministic character checks, NOT real teaching quality.
    return text + '\n\n' + '教学检查测试内容' * ((unit.min_chars-character_count(text))//8+15)


class TemplateRunner(TeachingRunner):
    def __init__(self, spec, *, bad_unit=None, fail_reviews=0, bad_review_id=False):
        super().__init__()
        self.spec, self.bad_unit, self.fail_reviews, self.bad_review_id = spec, bad_unit, fail_reviews, bad_review_id
        self.written, self.reviews = [], 0

    async def arun(self, name, inputs, context=None, schema=None):
        if name == 'write-lecture':
            index = context['unit_index']-1
            self.written.append((index, context))
            if self.bad_unit == index:
                return '# '+self.spec.title+'\n太短。'
            return sample_unit(self.spec, index)
        if name == 'review-lecture':
            self.reviews += 1
            failed = self.reviews <= self.fail_reviews
            return {'coverage_ok':not failed,'scope_ok':True,'examples_ok':True,'coherence_ok':True,
                    'missing_goal_ids':['UNKNOWN'] if self.bad_review_id else (['G01'] if failed else []),
                    'affected_units':[1] if failed else [],'issues':['第一单元缺少解释'] if failed else []}
        return await super().arun(name, inputs, context, schema)


def template_flow(runner, snapshots=None):
    return LectureFlow.build(runner=runner).restore(checkpoint=snapshots.append if snapshots is not None else None)


def kickoff(flow, spec):
    return flow.kickoff(inputs={'user_request':spec.raw_request,'student_profile':'{}','teaching_spec':spec.model_dump()})


def test_catalog_preserves_goals_order_and_budget():
    spec=resolve_request(selection())
    assert len(spec.goals)==26 and len(spec.course_order)==19 and len(spec.units)==6
    assert sum(u.min_chars for u in spec.units)==10000
    assert sum(u.max_chars for u in spec.units)==14000
    assert 'θ-comparable' in spec.raw_request and 'Tuple' in spec.raw_request and '多解释为什么' in spec.raw_request
    assert course_spec(course_prompt(spec))==spec
    assert resolve_request(selection().replace('\n','\r\n'))==spec
    assert resolve_request('我的完整自定义教学要求').raw_request=='我的完整自定义教学要求'
    assert course_prompt(resolve_request('普通主题'))=='普通主题'


@pytest.mark.parametrize('payload',[{},[],{'template_id':'../prompts','template_version':1,'request':''},
    {'template_id':'relational-algebra','template_version':99,'request':''},
    {'template_id':'relational-algebra','template_version':True,'request':''},
    {'template_id':'relational-algebra','template_version':1,'request':123}])
def test_invalid_template_selection_rejected_before_task_creation(system,payload):
    client,sessions,_=system
    response=client.post('/api/lecture',data={'prompt':PREFIX+json.dumps(payload),'model':'test','local':'true'})
    assert response.status_code==422
    with sessions() as db: assert db.query(Lecture).count()==0


def test_original_spec_reaches_every_phase_and_standalone_agent(monkeypatch):
    spec=resolve_request(selection('重点区分横向与纵向'))
    runner=TemplateRunner(spec)
    flow=template_flow(runner)
    markdown=kickoff(flow,spec)
    assert 10000<=character_count(markdown)<=14000
    assert flow.state.completed==list(STEPS) and flow.state.lecture_review.passed
    assert all(call[2]['original_request']==spec.raw_request for call in runner.calls)
    assert all(call[1]['teaching_spec']['additional_request']==spec.additional_request for call in runner.calls)
    assert len(runner.written)==6 and runner.reviews==1
    assert '自拟示例' in runner.written[0][1]['pdf_source']
    captured=[]
    monkeypatch.setattr(AgentFactory,'create',lambda **kwargs: captured.append(kwargs) or SimpleNamespace(kickoff=lambda *a,**k:SimpleNamespace(raw='答案')))
    AgentRuntime().run('answer-question',{'lecture_content':'课文','section_title':'全课','question':'为什么','chat_history':'[]','teaching_spec':spec.model_dump()})
    assert captured[0]['role']==spec.role


def test_unit_checkpoint_resume_skips_accepted_parts():
    spec=resolve_request(selection())
    snapshots=[]
    first=template_flow(TemplateRunner(spec),snapshots)
    kickoff(first,spec)
    partial=next(s for s in snapshots if len(s['lecture_parts'])==2 and len(s['completed'])==6)
    assert partial['version']==2
    resumed_runner=TemplateRunner(spec)
    resumed=LectureFlow.build(runner=resumed_runner).restore(partial)
    output=resumed.kickoff()
    assert [i for i,_ in resumed_runner.written]==[2,3,4,5]
    assert output=='\n\n'.join(first.state.lecture_parts)
    assert not resumed_runner.calls


def test_old_checkpoints_migrate_and_unknown_versions_fail():
    legacy={'version':1,'user_request':'普通主题','completed':[]}
    assert LectureState.model_validate(legacy).version==2
    with pytest.raises(ValueError): LectureState.model_validate({'version':99})
    with pytest.raises(ValueError): LectureState.model_validate({'lecture_parts':['未经过前六阶段']})


def test_invalid_unit_gets_one_repair_then_outputs_last_version():
    spec=resolve_request(selection())
    snapshots=[]
    runner=TemplateRunner(spec,bad_unit=0)
    flow=template_flow(runner,snapshots)
    markdown=kickoff(flow,spec)
    assert [i for i,_ in runner.written]==[0,0,1,2,3,4,5] and runner.reviews==1
    assert flow.state.completed==list(STEPS)
    assert markdown.startswith('# '+spec.title+'\n太短。')
    assert not flow.state.lecture_review.passed
    # A restart from an in-flight repair still respects the persisted repair budget.
    pending_snapshot=next(s for s in snapshots if s['pending_unit_repair']==0 and len(s['lecture_parts'])==0)
    resumed_runner=TemplateRunner(spec,bad_unit=0)
    resumed=LectureFlow.build(runner=resumed_runner).restore(pending_snapshot)
    resumed_markdown=resumed.kickoff()
    assert [i for i,_ in resumed_runner.written]==[0,1,2,3,4,5]
    assert resumed_markdown==markdown


def test_terminology_mismatch_in_unit_keeps_last_output_without_penalizing_later_units():
    spec=resolve_request(selection())
    term=spec.units[0].introduce_terms[0]
    class BadTermRunner(TemplateRunner):
        async def arun(self,name,inputs,context=None,schema=None):
            if name=='write-lecture':
                index=context['unit_index']-1
                self.written.append((index,context))
                text=sample_unit(self.spec,index)
                if index==0:
                    t=next(x for x in self.spec.terms if x.english==term)
                    return text.replace(f'**{t.english}（{t.chinese}，{t.japanese}）**：{t.explanation}',f'{t.english} 最终版说明')
                return text
            return await super().arun(name,inputs,context,schema)
    runner=BadTermRunner(spec)
    flow=template_flow(runner)
    markdown=kickoff(flow,spec)
    assert [i for i,_ in runner.written]==[0,0,1,2,3,4,5] and runner.reviews==1
    assert f'{term} 最终版说明' in markdown
    assert flow.state.completed==list(STEPS)


@pytest.mark.parametrize('failed_reviews',[1,2])
def test_semantic_review_repairs_affected_unit_with_bounded_recheck(failed_reviews):
    spec=resolve_request(selection())
    snapshots=[]
    runner=TemplateRunner(spec,fail_reviews=failed_reviews)
    flow=template_flow(runner,snapshots)
    markdown=kickoff(flow,spec)
    if failed_reviews==1:
        assert flow.state.lecture_review.passed
    else:
        assert not flow.state.lecture_review.passed
        assert markdown=='\n\n'.join(flow.state.lecture_parts)
        assert flow.state.completed==list(STEPS)
        assert LectureState.model_validate(flow.state.model_dump()).completed==list(STEPS)
        pre_complete=next(s for s in snapshots if s['lecture_audits']==2 and 'markdown' not in s['completed'])
        restarted=TemplateRunner(spec,fail_reviews=99)
        assert LectureFlow.build(runner=restarted).restore(pre_complete).kickoff()==markdown
        assert restarted.reviews==0 and restarted.written==[]
    assert [i for i,_ in runner.written]==[0,1,2,3,4,5,0]
    assert runner.reviews==2


def test_invalid_review_ids_and_review_errors_still_output_last_lecture():
    spec=resolve_request(selection())
    runner=TemplateRunner(spec,bad_review_id=True)
    flow=template_flow(runner)
    markdown=kickoff(flow,spec)
    assert flow.state.completed==list(STEPS)
    assert markdown=='\n\n'.join(flow.state.lecture_parts)
    assert flow.state.lecture_review.missing_goal_ids==[]

    class BrokenReviewRunner(TemplateRunner):
        async def arun(self,name,inputs,context=None,schema=None):
            if name=='review-lecture':
                return 'not-valid-json'
            return await super().arun(name,inputs,context,schema)
    broken_flow=template_flow(BrokenReviewRunner(spec))
    broken_md=kickoff(broken_flow,spec)
    assert broken_flow.state.completed==list(STEPS)
    assert broken_md=='\n\n'.join(broken_flow.state.lecture_parts)


def test_terminology_format_handles_overlapping_names_and_title():
    spec=resolve_request(selection())
    text='\n'.join(sample_unit(spec,i) for i in range(6))
    assert terminology_issues(text,spec)==[]
    assert terminology_issues(text.replace('Projection（投影，射影演算）','Projection'),spec)
    assert character_count('<!--隐藏内容-->\n# 中 A 1！')==3


def test_pdf_page_and_verbatim_tables_preserved(tmp_path):
    import pymupdf
    doc=pymupdf.open()
    page=doc.new_page()
    for y in (50,90,130): page.draw_line((50,y),(250,y))
    for x in (50,150,250): page.draw_line((x,50),(x,130))
    for x,y,text in [(60,75,'ID'),(160,75,'Name'),(60,115,'1'),(160,115,'Alice')]: page.insert_text((x,y),text)
    doc.new_page().insert_text((30,30),'Second page')
    path=tmp_path/'source.pdf';doc.save(path);doc.close()
    source=LectureService._extract_pdf(path)
    assert '[Page 1]' in source and '[Page 2]' in source
    assert '[Source tables, verbatim cells]' in source
    assert '[[["ID", "Name"], ["1", "Alice"]]]' in source
    empty=pymupdf.open();empty.new_page();p=tmp_path/'empty.pdf';empty.save(p);empty.close()
    with pytest.raises(HTTPException): LectureService._extract_pdf(p)


def test_template_api_snapshot_title_qa_practice_and_grading(system,monkeypatch):
    client,sessions,directory=system
    spec=resolve_request(selection())
    runners=[]
    def lecture(task_callback=None):
        runner=TemplateRunner(spec);runners.append(runner)
        return LectureFlow.build(runner=runner,task_callback=task_callback)
    monkeypatch.setattr(AgentManager,'lecture',lecture)
    task=client.post('/api/lecture',data={'prompt':selection().replace('\n','\r\n'),'model':'test','local':'true'}).json()['task_id']
    stream=client.get(f'/api/lecture/stream/{task}').text
    events=[json.loads(line[6:]) for line in stream.splitlines() if line.startswith('data: ')]
    assert [e['index'] for e in events if e['type']=='step']==list(range(7))
    assert events[-1]['type']=='result'
    lecture_id=events[-1]['data']['id']
    assert events[-1]['data']['title']==spec.title
    saved=TaskStore.for_sessions(sessions).get(task)
    assert saved['payload']['teaching_spec']['raw_request']==spec.raw_request
    assert saved['state']['lecture_review']['coverage_ok'] is True
    with sessions() as db:
        lecture=db.get(Lecture,lecture_id)
        assert lecture.prompt.startswith(SNAPSHOT_PREFIX)
        assert course_spec(lecture.prompt)==spec
        assert db.query(StudentProfile).count()==0
    captured=[]
    class Invocation:
        def __init__(self,kind): self.kind=kind
        def kickoff(self,inputs):
            captured.append((self.kind,inputs))
            if self.kind=='qa': return '先追踪输入 Relation。'
            if self.kind=='practice': return practice_output()
            evidence=json.loads(inputs['student_answers'])
            return {'questions':[{'question_id':a['question_id'],'score':90,'explanation':'理解正确'} for a in evidence]}
    monkeypatch.setattr(AgentManager,'qa',lambda:Invocation('qa'))
    monkeypatch.setattr(AgentManager,'practice',lambda:Invocation('practice'))
    monkeypatch.setattr(AgentManager,'evaluate',lambda:Invocation('grade'))
    assert client.post('/api/chat',json={'lecture_id':lecture_id,'question':'什么是连接'}).status_code==200
    practice=client.post('/api/practice/generate',json={'lecture_id':lecture_id}).json()
    response=client.post('/api/practice/submit',json={'practice_id':practice['practice_id'],'answers':[{'question_id':q['id'],'answer':'答案'} for q in practice['questions']]})
    assert response.status_code==200 and response.json()['score']==90
    assert [kind for kind,_ in captured]==['qa','practice','grade']
    assert all(data['teaching_spec']==spec.model_dump() for _,data in captured)
    assert len(practice['questions'])==7


def test_unpassed_lecture_acceptance_still_publishes_last_markdown(system,monkeypatch):
    client,sessions,directory=system
    spec=resolve_request(selection())
    monkeypatch.setattr(AgentManager,'lecture',lambda task_callback=None:LectureFlow.build(runner=TemplateRunner(spec,bad_unit=0),task_callback=task_callback))
    task=client.post('/api/lecture',data={'prompt':selection(),'model':'test','local':'true'}).json()['task_id']
    stream=client.get(f'/api/lecture/stream/{task}').text
    assert '"type": "result"' in stream and '"type": "error"' not in stream
    with sessions() as db:
        lecture=db.query(Lecture).one()
        assert lecture.status=='completed'
    md_files=list((directory/'markdown').glob('*.md'))
    assert len(md_files)==1 and '太短。' in md_files[0].read_text(encoding='utf-8')


def test_all_preexisting_markdown_frozen():
    from markdown_baselines import assert_historical_markdown
    root=Path(__file__).resolve().parents[1]
    baseline=json.loads((root/'docs/evidence/teaching-template/markdown-baseline.json').read_text())
    assert_historical_markdown(root, baseline)


def test_long_course_survives_process_kill_during_third_unit(system):
    import os, subprocess, sys, time
    from backend.database.models import GenerationTask
    client,sessions,directory=system
    spec=resolve_request(selection('原始约束快照'))
    snapshots=[]
    kickoff(template_flow(TemplateRunner(spec),snapshots),spec)
    partial=next(s for s in snapshots if len(s['lecture_parts'])==2 and len(s['completed'])==6)
    with sessions() as db:
        lecture=Lecture(title=spec.title,prompt=course_prompt(spec),status='generating',markdown_path='')
        db.add(lecture);db.flush();lecture_id=lecture.id
        db.add(GenerationTask(id='template-process-task',lecture_id=lecture_id,status='running'))
        db.commit();database_url=str(db.get_bind().url)
    store=TaskStore.for_sessions(sessions)
    store.create('template-process-task',{'prompt':selection(),'teaching_spec':spec.model_dump(),'pdf_path':'','pdf_name':None,'pdf_content':'未提供 PDF','student_profile':'{}','model':'test','local':True},'')
    store.checkpoint('template-process-task',partial,STEP_LABELS)
    marker=directory/'unit-worker.txt'
    environment={**os.environ,'DATABASE_URL':database_url,'STORAGE_DIR':str(directory/'storage'),
        'UPLOAD_DIR':str(directory/'uploads'),'MARKDOWN_DIR':str(directory/'markdown'),
        'OTEL_SDK_DISABLED':'true','CREWAI_DISABLE_TELEMETRY':'true'}
    worker=Path(__file__).parent/'helpers/template_recovery_worker.py'
    process=subprocess.Popen([sys.executable,str(worker),'pause',str(marker)],env=environment,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    try:
        deadline=time.monotonic()+15
        while not marker.exists() and time.monotonic()<deadline:
            if process.poll() is not None: raise AssertionError(process.stderr.read().decode())
            time.sleep(.05)
        assert marker.read_text()=='3'
    finally:
        process.kill();process.wait(timeout=5);process.stderr.close()
    assert len(store.get('template-process-task')['state']['lecture_parts'])==2
    resumed=subprocess.run([sys.executable,str(worker),'resume',str(marker)],env=environment,capture_output=True,text=True,timeout=20)
    assert resumed.returncode==0,resumed.stderr
    assert marker.read_text()=='3,3,4,5,6'
    assert client.get(f'/api/lecture/tasks/template-process-task').json()['status']=='completed'
    assert client.get(f'/api/lecture/{lecture_id}').json()['title']==spec.title
    assert store.get('template-process-task')['state']['teaching_spec']['additional_request']=='原始约束快照'
    with sessions() as db: assert db.query(Lecture).count()==1
