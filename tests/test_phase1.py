"""Business regressions with a deterministic AI boundary; no external API calls."""
import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from backend.app import app
from backend.config import settings
from backend.core.model_manager import ModelManager
from backend.core.progress_store import ProgressStore
from backend.core.structured_output import parse_output
from backend.crews.crew_manager import CrewManager
from backend.database import db as database
from backend.database.db import Base
from backend.database.models import Lecture, LectureSection, ChatHistory, Practice, PracticeQuestion, StudentProfile, GenerationTask
from backend.database.init_db import init_database
from backend.models.ai_models import GeneratedPractice
from backend.services import lecture_service, profile_service
from backend.services.markdown_service import MarkdownService
from backend.services.profile_service import ProfileService


class FakeCrew:
    def __init__(self, result=None, handler=None):
        self.result, self.handler = result, handler
    def kickoff(self, inputs):
        return self.handler(inputs) if self.handler else self.result


@pytest.fixture
def system(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/test.db", connect_args={"check_same_thread": False})
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessions)
    monkeypatch.setattr(lecture_service, "SessionLocal", sessions)
    monkeypatch.setattr(profile_service, "SessionLocal", sessions)
    import backend.database.init_db as init_module
    monkeypatch.setattr(init_module, "init_database", lambda: init_database(engine))
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "MARKDOWN_DIR", tmp_path / "markdown")
    monkeypatch.setattr(ProfileService, "schedule", lambda lecture_id: None)
    monkeypatch.setattr(ModelManager, "configure_saved", lambda db: None)
    with TestClient(app) as client:
        yield client, sessions, tmp_path
    engine.dispose()


def make_lecture(sessions, directory, markdown="# 基础\n正文\n## 子章节\n子章节内容\n# 基础\n第二章"):
    path = directory / "lesson.md"
    path.write_text(markdown)
    with sessions() as db:
        lecture = Lecture(title="测试课", prompt="学习", markdown_path=str(path), status="completed")
        db.add(lecture); db.flush()
        MarkdownService.save_sections(db, lecture.id, markdown)
        db.commit()
        return lecture.id


def practice_output():
    return {"questions": [{"difficulty": difficulty, "knowledge_point": "基础",
                           "question": f"问题 {index}", "reference_answer": "正确答案"}
                          for index, difficulty in enumerate(["easy"] * 3 + ["medium"] * 2 + ["hard"] * 2)]}


@pytest.fixture
def practice_system(system, monkeypatch):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    monkeypatch.setattr(CrewManager, "practice", lambda: FakeCrew(practice_output()))
    generated = client.post("/api/practice/generate", json={"lecture_id": lecture_id})
    assert generated.status_code == 200
    practice = generated.json()
    ids = [q["id"] for q in practice["questions"]]
    calls = []
    def grade(inputs):
        evidence = json.loads(inputs["student_answers"])
        calls.append(evidence)
        return {"questions": [{"question_id": q["question_id"], "score": 90,
                               "explanation": "理解正确", "improvement": ""} for q in evidence],
                "explanation": "总体良好"}
    monkeypatch.setattr(CrewManager, "evaluate", lambda: FakeCrew(handler=grade))
    return client, sessions, practice["practice_id"], ids, calls


def test_lifespan_and_profile_settings(system, monkeypatch):
    client, sessions, _ = system
    monkeypatch.setattr(settings, "MODEL_NAME", "")
    monkeypatch.setattr(settings, "MODEL_PROVIDER", None)
    monkeypatch.setattr(settings, "USE_LOCAL_MODEL", False)
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "")
    with sessions() as db:
        assert set(inspect(db.bind).get_table_names()) == {
            'settings', 'lectures', 'chat_history', 'profile', 'lecture_sections',
            'practice', 'student_profile', 'practice_questions', 'generation_tasks',
            'schema_migrations', 'chat_requests',
        }
    assert client.get("/api/settings").json() == {"success": False}
    assert client.get("/api/profile").json()["nickname"] == ""
    assert client.put("/api/profile", json={"nickname": "学生", "difficulty": "初学者"}).status_code == 200
    assert client.get("/api/profile").json()["nickname"] == "学生"
    assert client.post("/api/settings", json={"model_name": "test", "use_local_model": True}).status_code == 200
    assert client.post("/api/settings", json={"model_name": "   "}).status_code == 422


def test_additive_old_database_upgrade(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/old.db")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE lectures (id INTEGER PRIMARY KEY, title TEXT, prompt TEXT, markdown_path TEXT, pdf_path TEXT, created_at DATETIME)"))
        conn.execute(text("INSERT INTO lectures (id,title) VALUES (1,'旧课')"))
    init_database(engine); init_database(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT title,status FROM lectures WHERE id=1")).one() == ("旧课", "completed")
    engine.dispose()


def test_markdown_code_and_duplicate_titles():
    sections = MarkdownService.split_sections("前言\n# **重复**\n正文\n```python\n# 代码注释\n```\n## 重复\n内容\n")
    assert [s["title"] for s in sections] == ["重复", "重复"]
    assert "# 代码注释" in sections[0]["content"]


def test_qa_full_and_section_persistence(system, monkeypatch):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    captured = []
    monkeypatch.setattr(CrewManager, "qa", lambda: FakeCrew(handler=lambda inputs: captured.append(inputs) or "回答"))
    full = client.post("/api/chat", json={"lecture_id": lecture_id, "question": "为什么"})
    assert full.status_code == 200 and full.json()["answer"] == "回答"
    detail = client.get(f"/api/lecture/{lecture_id}").json()
    first = detail["sections"][0]["id"]
    scoped = client.post("/api/chat", json={"lecture_id": lecture_id, "section_id": first, "question": "章节问题"})
    assert scoped.status_code == 200
    assert "子章节内容" in captured[-1]["lecture_content"]
    assert "第二章" not in captured[-1]["lecture_content"]
    assert len(client.get(f"/api/lecture/{lecture_id}").json()["chats"]) == 2
    with sessions() as db:
        assert all(c.created_at is not None for c in db.query(ChatHistory).all())
    assert client.post("/api/chat", json={"lecture_id": lecture_id, "section_id": 9999, "question": "问题"}).status_code == 404
    assert client.post("/api/chat", json={"lecture_id": 9999, "question": "问题"}).status_code == 404


def test_qa_history_is_real_text(system, monkeypatch):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    captured = []
    monkeypatch.setattr(CrewManager, "qa", lambda: FakeCrew(handler=lambda inputs: captured.append(inputs) or "先前解释"))
    for _ in range(2):
        client.post("/api/chat", json={"lecture_id": lecture_id, "question": "真实问题"})
    assert json.loads(captured[-1]["chat_history"])[0] == {"question": "真实问题", "answer": "先前解释"}


def test_generate_requires_json_and_persists(practice_system):
    client, sessions, practice_id, ids, _ = practice_system
    assert len(ids) == 7
    with sessions() as db:
        assert db.get(Practice, practice_id)
        assert db.query(PracticeQuestion).filter_by(practice_id=practice_id).count() == 7
    assert client.post("/api/practice/generate?lecture_id=1").status_code == 422


def test_submit_grades_all_and_idempotent(practice_system):
    client, sessions, practice_id, ids, calls = practice_system
    payload = {"practice_id": practice_id, "answers": [{"question_id": qid, "answer": "我的答案"} for qid in ids]}
    response = client.post("/api/practice/submit", json=payload)
    assert response.status_code == 200
    assert response.json()["score"] == 90 and response.json()["passed"]
    assert client.post("/api/practice/submit", json=payload).json() == response.json()
    assert len(calls) == 1
    with sessions() as db:
        assert all(q.score == 90 and q.student_answer == "我的答案" and q.explanation
                   for q in db.query(PracticeQuestion).all())


@pytest.mark.parametrize("kind", ["foreign", "duplicate", "missing"])
def test_invalid_answers_do_not_write(practice_system, kind):
    client, sessions, practice_id, ids, calls = practice_system
    answers = [{"question_id": qid, "answer": "答案"} for qid in ids]
    if kind == "foreign": answers[0]["question_id"] = 9999
    elif kind == "duplicate": answers[0]["question_id"] = answers[1]["question_id"]
    else: answers.pop()
    assert client.post("/api/practice/submit", json={"practice_id": practice_id, "answers": answers}).status_code == 422
    assert not calls
    with sessions() as db:
        assert all(q.student_answer is None for q in db.query(PracticeQuestion).all())


def test_empty_answers_are_zero_without_auto_generation(practice_system):
    client, _, practice_id, ids, _ = practice_system
    result = client.post("/api/practice/submit", json={"practice_id": practice_id,
        "answers": [{"question_id": qid, "answer": ""} for qid in ids]}).json()
    assert result["score"] == 0 and not result["passed"]
    assert "new_practice" not in result


def test_bad_ai_output_rolls_back(practice_system, monkeypatch):
    client, sessions, practice_id, ids, _ = practice_system
    monkeypatch.setattr(CrewManager, "evaluate", lambda: FakeCrew({"questions": [{"question_id": 9999, "score": 80, "explanation": "错题"}]}))
    response = client.post("/api/practice/submit", json={"practice_id": practice_id,
        "answers": [{"question_id": qid, "answer": "答案"} for qid in ids]})
    assert response.status_code == 502
    with sessions() as db:
        assert db.get(Practice, practice_id).status == "generated"
        assert all(q.student_answer is None for q in db.query(PracticeQuestion).all())


def test_invalid_generation_not_saved(system, monkeypatch):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    monkeypatch.setattr(CrewManager, "practice", lambda: FakeCrew({"questions": []}))
    assert client.post("/api/practice/generate", json={"lecture_id": lecture_id}).status_code == 502
    with sessions() as db:
        assert db.query(Practice).count() == 0


def test_lecture_generation_and_replay(system, monkeypatch):
    client, sessions, _ = system
    def lecture(task_callback=None):
        def run(inputs):
            assert "未提供 PDF" in inputs["pdf_content"]
            for _ in range(7): task_callback(None)
            return "# 完整课程\n解释内容"
        return FakeCrew(handler=run)
    monkeypatch.setattr(CrewManager, "lecture", lecture)
    response = client.post("/api/lecture", data={"prompt": "学 Python", "api_key": "test", "model": "test", "local": "false"})
    assert response.status_code == 200
    task_id = response.json()["task_id"]
    streamed = client.get(f"/api/lecture/stream/{task_id}").text
    assert '"type": "result"' in streamed
    replay = client.get(f"/api/lecture/stream/{task_id}").text
    assert [line for line in replay.splitlines() if line.startswith("data:")] == [line for line in streamed.splitlines() if line.startswith("data:")]
    state = client.get(f"/api/lecture/tasks/{task_id}").json()
    assert state["status"] == "completed"
    detail = client.get(f"/api/lecture/{state['lecture_id']}").json()
    assert detail["sections"] and detail["pdf_path"] is None
    with sessions() as db:
        assert db.query(StudentProfile).count() == 0


def test_failure_task_status(system, monkeypatch):
    client, sessions, _ = system
    def fail(inputs): raise RuntimeError("simulated failure")
    monkeypatch.setattr(CrewManager, "lecture", lambda task_callback=None: FakeCrew(handler=fail))
    job = client.post("/api/lecture", data={"prompt": "学习", "model": "test", "local": "true"}).json()
    assert '"type": "error"' in client.get(f"/api/lecture/stream/{job['task_id']}").text
    with sessions() as db:
        assert db.query(Lecture).one().status == "failed"
        assert not db.query(LectureSection).count()


def test_pdf_upload_download_and_invalid(system, monkeypatch):
    import pymupdf
    client, _, _ = system
    doc = pymupdf.open(); page = doc.new_page(); page.insert_text((30, 30), "Teaching content")
    pdf = doc.tobytes(); doc.close()
    captured = []
    monkeypatch.setattr(CrewManager, "lecture", lambda task_callback=None: FakeCrew(handler=lambda inputs: captured.append(inputs) or "# 课程\n正文"))
    data = {"prompt": "学习 PDF", "model": "test", "local": "true"}
    job = client.post("/api/lecture", data=data, files={"pdf": ("book.pdf", pdf, "application/pdf")}).json()
    client.get(f"/api/lecture/stream/{job['task_id']}")
    task = client.get(f"/api/lecture/tasks/{job['task_id']}").json()
    detail = client.get(f"/api/lecture/{task['lecture_id']}").json()
    assert client.get(detail["pdf_path"]).content == pdf
    assert "Teaching content" in captured[0]["pdf_content"]
    assert client.post("/api/lecture", data=data, files={"pdf": ("bad.pdf", b"not pdf")}).status_code == 422


def test_profile_receives_evidence_and_preferences(system, monkeypatch):
    client, sessions, directory = system
    lecture_id = make_lecture(sessions, directory)
    client.put("/api/profile", json={"language": "日语", "difficulty": "入门"})
    captured = []
    profile = {"mastered": [], "weak": ["概念"], "misconceptions": [], "learning_style": "例子",
               "preferred_examples": "生活", "difficulty": "入门", "teaching_speed": "慢"}
    monkeypatch.setattr(CrewManager, "profile", lambda: FakeCrew(handler=lambda inputs: captured.append(json.loads(inputs["evidence"])) or profile))
    with sessions() as db:
        ProfileService.update(db, lecture_id)
        assert not captured
        db.add(ChatHistory(lecture_id=lecture_id, question="不理解", answer="解释")); db.commit()
        ProfileService.update(db, lecture_id)
        assert captured[0]["chats"][0]["question"] == "不理解"
        assert "日语" in ProfileService.get_context(db)
    assert client.get("/api/profile/learning").json()["profile"]["mastered"] == []


def test_ai_json_fences_and_invalid_distribution():
    assert len(parse_output("```json\n" + json.dumps(practice_output()) + "\n```", GeneratedPractice).questions) == 7
    wrong = practice_output(); wrong["questions"][0]["difficulty"] = "hard"
    with pytest.raises(Exception) as exc:
        parse_output(wrong, GeneratedPractice)
    assert exc.value.status_code == 502


def test_model_context_isolated_between_threads(monkeypatch):
    import crewai
    monkeypatch.setattr(crewai, "LLM", lambda **kwargs: SimpleNamespace(**kwargs))
    barrier = threading.Barrier(2)
    def run(name):
        ModelManager.configure(name, name, False)
        barrier.wait()
        return ModelManager.get_llm()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(run, "model-a"); second = pool.submit(run, "model-b")
        assert first.result().api_key == "model-a"
        assert second.result().api_key == "model-b"


def test_progress_expiry_and_resume(monkeypatch):
    ProgressStore.create("test-expiry")
    ProgressStore.push("test-expiry", {"type": "init"})
    ProgressStore.push("test-expiry", {"type": "result"})
    assert ProgressStore.read("test-expiry", 1)[0] == [{"type": "result"}]
    ProgressStore.push_done("test-expiry")
    monkeypatch.setattr(settings, "TASK_TTL_SECONDS", 0)
    assert ProgressStore.read("test-expiry") is None


def test_generation_capacity_and_upload_limit(system, monkeypatch):
    client, _, _ = system
    class Full:
        def acquire(self, blocking=False): return False
    monkeypatch.setattr(lecture_service, "_slots", Full())
    assert client.post("/api/lecture", data={"prompt":"学习", "model":"test", "local":"true"}).status_code == 429


def test_concurrent_submit_runs_one_grader(practice_system, monkeypatch):
    client, sessions, practice_id, ids, _ = practice_system
    entered, release = threading.Event(), threading.Event()
    def grade(inputs):
        entered.set()
        assert release.wait(5)
        evidence = json.loads(inputs["student_answers"])
        return {"questions": [{"question_id": q["question_id"], "score": 80, "explanation":"正确"} for q in evidence]}
    monkeypatch.setattr(CrewManager, "evaluate", lambda: FakeCrew(handler=grade))
    payload = {"practice_id":practice_id,"answers":[{"question_id":qid,"answer":"答案"} for qid in ids]}
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, "/api/practice/submit", json=payload)
        assert entered.wait(5)
        second = client.post("/api/practice/submit", json=payload)
        release.set()
        assert first.result().status_code == 200
        assert second.status_code == 409


def test_profile_failure_does_not_change_saved_grade(practice_system, monkeypatch):
    client, sessions, practice_id, ids, _ = practice_system
    result = client.post("/api/practice/submit", json={"practice_id":practice_id,
        "answers":[{"question_id":qid,"answer":"答案"} for qid in ids]})
    monkeypatch.setattr(CrewManager, "profile", lambda: FakeCrew("invalid JSON"))
    with sessions() as db:
        lecture_id = db.get(Practice, practice_id).lecture_id
        with pytest.raises(Exception): ProfileService.update(db, lecture_id)
        db.rollback()
        assert db.get(Practice, practice_id).status == "submitted"
        assert db.get(Practice, practice_id).total_score == result.json()["score"]


def test_restart_marks_pending_tasks_failed(system):
    client, sessions, _ = system
    with sessions() as db:
        lecture = Lecture(title="中断", status="generating")
        db.add(lecture); db.flush()
        db.add(GenerationTask(id="interrupted", lecture_id=lecture.id, status="running"))
        db.commit()
    # Enter a new app lifecycle to simulate a restart on the same database.
    with TestClient(app) as restarted:
        assert restarted.get("/api/lecture/tasks/interrupted").json()["status"] == "failed"
    with sessions() as db:
        assert db.query(Lecture).one().status == "failed"
