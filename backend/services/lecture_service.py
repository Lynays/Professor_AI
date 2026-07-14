import asyncio
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from backend.crews.crew_manager import CrewManager
from backend.core.model_manager import ModelManager
from backend.core.progress_store import ProgressStore
from backend.database.db import SessionLocal
from backend.database.models import Lecture
from backend.models.response_models import LectureResponse
from backend.services.markdown_service import MarkdownService


# 和 LectureCrew 里 tasks=[...] 的顺序严格对应，
# 用于把 task_callback 触发的第 N 次完成，映射成一句人话进度提示。
STEP_LABELS = [
    "正在理解你的学习需求",
    "正在阅读并解析PDF内容",
    "正在分析知识点依赖关系",
    "正在构建课程大纲",
    "正在检查大纲质量",
    "正在优化课程大纲",
    "正在生成完整讲义内容",
]


class LectureService:

    UPLOAD_DIR = Path("uploads")
    MARKDOWN_DIR = Path("outputs")

    @classmethod
    async def generate_stream(
            cls,

            prompt: str,

            pdf_file=None,

            api_key: str = "",

            model: str = "",

            use_local_model: bool = False,
    ) -> str:
        """
        立即返回 task_id，真正的 Crew 执行放到后台线程里跑，
        不阻塞这个请求。前端拿到 task_id 后去连 SSE 接口订阅进度。
        """

        cls.UPLOAD_DIR.mkdir(exist_ok=True)
        cls.MARKDOWN_DIR.mkdir(exist_ok=True)

        task_id = str(uuid.uuid4())
        ProgressStore.create(task_id)

        # UploadFile 的 .read() 必须在当前的 async 上下文里做完，
        # 不能带着 UploadFile 对象丢到另一个线程里用。
        pdf_name = None
        pdf_bytes = None

        if pdf_file is not None:
            pdf_name = pdf_file.filename
            pdf_bytes = await pdf_file.read()

        # 丢到后台线程执行，不 await 它（不阻塞当前请求返回）
        asyncio.create_task(
            asyncio.to_thread(
                cls._run_sync,
                task_id,
                prompt,
                pdf_bytes,
                pdf_name,
                api_key,
                model,
                use_local_model,
            )
        )

        return task_id

    @classmethod
    def _run_sync(
            cls,
            task_id: str,
            prompt: str,
            pdf_bytes: bytes | None,
            pdf_name: str | None,
            api_key: str,
            model: str,
            use_local_model: bool,
    ):
        """
        真正执行 Crew 的地方，运行在独立线程里，
        用独立的 DB session（不能用请求级别那个，请求已经返回了）。
        """

        db: Session = SessionLocal()

        try:
            pdf_path = None

            if pdf_bytes is not None:
                filename = f"{uuid.uuid4()}_{pdf_name}"
                pdf_path = cls.UPLOAD_DIR / filename

                with open(pdf_path, "wb") as f:
                    f.write(pdf_bytes)

                pdf_path = str(pdf_path)

            lecture = Lecture(
                title=prompt[:40].strip(),
                prompt=prompt,
                pdf_path=pdf_path,
                markdown_path=""
            )

            db.add(lecture)
            db.commit()
            db.refresh(lecture)

            ModelManager.configure(
                api_key=api_key,
                model=model,
                use_local_model=use_local_model
            )

            step_counter = {"index": 0}

            def on_task_complete(output):
                idx = step_counter["index"]
                if idx < len(STEP_LABELS):
                    ProgressStore.push(task_id, {
                        "type": "step",
                        "index": idx,
                        "total": len(STEP_LABELS),
                        "label": STEP_LABELS[idx],
                    })
                step_counter["index"] += 1

            crew = CrewManager.lecture(task_callback=on_task_complete)

            from backend.services.profile_service import ProfileService

            profile_context = ProfileService.get_context(db)

            # 一开始就把完整步骤列表推给前端，让它先渲染出"待完成"的骨架
            ProgressStore.push(task_id, {
                "type": "init",
                "steps": STEP_LABELS,
            })

            result = crew.kickoff(
                inputs={
                    "user_request": prompt,
                    "pdf_path": pdf_path,
                    "student_profile": profile_context
                }
            )

            markdown = str(result)

            md_path = cls.MARKDOWN_DIR / f"{lecture.id}.md"
            lecture.markdown_path = str(md_path)

            MarkdownService.save_markdown(md_path, markdown)
            MarkdownService.save_sections(db, lecture.id, markdown)

            ProfileService.update(db=db, lecture_id=lecture.id)

            db.commit()

            response = LectureResponse(
                success=True,
                message="Lecture generated.",
                id=lecture.id,
                title=lecture.title,
                markdown=markdown,
                markdown_path=lecture.markdown_path,
                pdf_path=lecture.pdf_path,
                pdf_name=pdf_name,
                created_at=str(lecture.created_at)
            )

            ProgressStore.push(task_id, {
                "type": "result",
                "data": response.model_dump(),
            })

        except Exception as e:
            ProgressStore.push(task_id, {
                "type": "error",
                "message": str(e),
            })

        finally:
            ProgressStore.push_done(task_id)
            db.close()
