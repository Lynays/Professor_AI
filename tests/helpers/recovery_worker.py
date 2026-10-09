"""Child process used to verify recovery after an actual forced termination."""
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.runtime.agent_manager import AgentManager
from backend.services.lecture_service import LectureService
from backend.workflows.lecture_flow import LectureFlow


class Runner:
    async def arun(self, name, inputs, context=None, schema=None):
        if sys.argv[1] == "pause":
            Path(sys.argv[2]).write_text(name)
            time.sleep(120)  # Parent kills this process; this is not a production sleep.
        values = {
            "build-outline": {"lesson_flow": [{"title": "恢复函数", "objective": "理解函数", "concepts": ["函数"]}]},
            "check-outline": {"coverage_score": 100, "ordering_ok": True, "depth_ok": True,
                              "redundancy_found": False, "missing_topics": [], "repair_needed": False, "repair_suggestions": []},
            "write-lecture": "# 恢复函数\n从持久化检查点继续。",
        }
        return values[name]


AgentManager.lecture = staticmethod(lambda task_callback=None: LectureFlow.build(runner=Runner(), task_callback=task_callback))


async def main():
    await LectureService.recover()
    await LectureService.drain()


asyncio.run(main())
