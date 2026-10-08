import asyncio
import threading
import uuid
from pathlib import Path
from fastapi import HTTPException
from backend.config import settings
from backend.crews.crew_manager import CrewManager
from backend.core.model_manager import ModelManager
from backend.core.progress_store import ProgressStore
from backend.database.db import SessionLocal
from backend.database.models import Lecture, GenerationTask
from backend.services.markdown_service import MarkdownService
from backend.services.content_service import pdf_url
from backend.services.profile_service import ProfileService

STEP_LABELS = ["理解学习需求", "分析教材内容（无 PDF 时跳过教材）", "分析知识点依赖",
               "构建课程大纲", "检查大纲质量", "修订课程大纲", "生成讲义"]
_slots = threading.BoundedSemaphore(settings.MAX_GENERATION_CONCURRENCY)
_background = set()


class LectureService:
    @classmethod
    async def generate_stream(cls, prompt, pdf_file=None, api_key="", model="", use_local_model=False):
        if not prompt.strip() or not model.strip():
            raise HTTPException(422, "学习需求和模型名称不能为空")
        if not use_local_model and not api_key.strip():
            raise HTTPException(422, "云端模型需要 API Key")
        if not _slots.acquire(blocking=False):
            raise HTTPException(429, "课程生成任务已满，请稍后重试")
        try:
            pdf_name, pdf_bytes = None, None
            if pdf_file:
                pdf_name = Path(pdf_file.filename or "material.pdf").name
                pdf_bytes = await pdf_file.read(settings.MAX_UPLOAD_BYTES + 1)
                if len(pdf_bytes) > settings.MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "PDF 超过上传大小限制")
                if not pdf_name.lower().endswith(".pdf") or not pdf_bytes.startswith(b"%PDF-"):
                    raise HTTPException(422, "请上传有效 PDF 文件")
            task_id = str(uuid.uuid4())
            with SessionLocal() as db:
                db.add(GenerationTask(id=task_id, status="queued"))
                db.commit()
            ProgressStore.create(task_id)
            task = asyncio.create_task(asyncio.to_thread(cls._run_sync, task_id, prompt,
                                                        pdf_bytes, pdf_name, api_key, model, use_local_model))
            _background.add(task)
            task.add_done_callback(_background.discard)
            return task_id
        except Exception:
            _slots.release()
            raise

    @classmethod
    def _run_sync(cls, task_id, prompt, pdf_bytes, pdf_name, api_key, model, use_local_model):
        db = SessionLocal()
        lecture_id = None
        md_path = None
        completed = False
        pdf_path = None
        try:
            pdf_path, pdf_content = None, "未提供 PDF，请围绕学生需求设计课程，不要虚构教材。"
            if pdf_bytes is not None:
                import pymupdf
                try:
                    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
                        if document.needs_pass:
                            raise ValueError("PDF requires a password")
                        texts = [page.get_text() for page in document]
                        pdf_content = "\n".join(f"[Page {i + 1}]\n{text}" for i, text in enumerate(texts))
                        if not any(text.strip() for text in texts):
                            raise ValueError("No extractable text")
                        if len(pdf_content) > settings.MAX_PDF_TEXT_CHARS:
                            raise ValueError("PDF text exceeds context limit")
                except Exception as exc:
                    raise HTTPException(422, "PDF 无法解析、需要密码或文本超过限制") from exc
                settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
                pdf_path = settings.UPLOAD_DIR / f"{uuid.uuid4()}_{pdf_name}"
                pdf_path.write_bytes(pdf_bytes)
            lecture = Lecture(title=prompt[:40].strip(), prompt=prompt, status="generating",
                              pdf_path=str(pdf_path) if pdf_path else None, markdown_path="")
            db.add(lecture)
            db.flush()
            lecture_id = lecture.id
            job = db.get(GenerationTask, task_id)
            job.lecture_id, job.status = lecture_id, "running"
            db.commit()
            ModelManager.configure(api_key, model, use_local_model)
            count = 0
            def on_task_complete(output):
                nonlocal count
                if count < len(STEP_LABELS):
                    ProgressStore.push(task_id, {"type": "step", "index": count,
                                                "total": len(STEP_LABELS), "label": STEP_LABELS[count]})
                count += 1
            ProgressStore.push(task_id, {"type": "init", "steps": STEP_LABELS})
            result = CrewManager.lecture(task_callback=on_task_complete).kickoff(inputs={
                "user_request": prompt, "pdf_path": str(pdf_path) if pdf_path else "",
                "pdf_content": pdf_content, "student_profile": ProfileService.get_context(db)})
            markdown = str(result).strip()
            if not markdown:
                raise ValueError("Empty lecture")
            md_path = settings.MARKDOWN_DIR / f"{lecture_id}.md"
            MarkdownService.save_markdown(md_path, markdown)
            lecture.markdown_path = str(md_path)
            MarkdownService.save_sections(db, lecture_id, markdown)
            lecture.status = "completed"
            job.status = "completed"
            db.commit()
            completed = True
            ProgressStore.push(task_id, {"type": "result", "data": {
                "success": True, "id": lecture.id, "title": lecture.title,
                "markdown": markdown, "markdown_path": lecture.markdown_path,
                "pdf_path": pdf_url(lecture), "pdf_name": pdf_name,
                "created_at": str(lecture.created_at)}})
            # No mastery update here: lecture generation is not learning evidence.
        except Exception as exc:
            db.rollback()
            if md_path and not completed:
                md_path.unlink(missing_ok=True)
            message = exc.detail if isinstance(exc, HTTPException) else "课程生成失败，请检查模型配置并重试"
            job = db.get(GenerationTask, task_id)
            if job:
                job.status, job.error = "failed", message
            lecture = db.get(Lecture, lecture_id) if lecture_id else None
            if lecture:
                lecture.status, lecture.error = "failed", message
            elif pdf_path:
                pdf_path.unlink(missing_ok=True)
            db.commit()
            ProgressStore.push(task_id, {"type": "error", "message": message})
        finally:
            ProgressStore.push_done(task_id)
            db.close()
            _slots.release()
