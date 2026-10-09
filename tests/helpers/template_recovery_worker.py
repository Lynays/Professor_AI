"""Actual process restart at an in-progress long-lecture unit."""
import asyncio
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_teaching_templates import TemplateRunner
from backend.runtime.agent_manager import AgentManager
from backend.runtime.task_store import TaskStore
from backend.teaching_templates.models import TeachingSpec
from backend.services.lecture_service import LectureService
from backend.workflows.lecture_flow import LectureFlow
spec=TeachingSpec.model_validate(TaskStore.for_sessions().get('template-process-task')['payload']['teaching_spec'])
class Runner(TemplateRunner):
    async def arun(self,name,inputs,context=None,schema=None):
        if sys.argv[1]=='pause' and name=='write-lecture':
            Path(sys.argv[2]).write_text(str(context['unit_index']))
            time.sleep(120)
        if name=='write-lecture':
            with Path(sys.argv[2]).open('a') as log: log.write(f",{context['unit_index']}")
        return await super().arun(name,inputs,context,schema)
AgentManager.lecture=staticmethod(lambda task_callback=None:LectureFlow.build(runner=Runner(spec),task_callback=task_callback))
async def main():
    await LectureService.recover()
    await LectureService.drain()
asyncio.run(main())
