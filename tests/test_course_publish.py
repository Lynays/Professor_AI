"""Unit tests for CoursePublishService: drafts, units, PDF tables, validation, revision, rollback."""
from datetime import datetime, UTC
import json
from pathlib import Path

import pymupdf
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.config import settings
from backend.database.db import configure_sqlite_engine
from backend.database.init_db import init_database
from backend.database.models import ChatHistory, Lecture, LectureSection, Practice, PracticeQuestion, StudentProfile
from backend.services.course_publish_service import CoursePublishError, CoursePublishService


def _sample_course_plan():
    topics = [
        "问题引入",
        "核心概念",
        "基本操作",
        "进阶推理",
        "边界辨析",
        "综合实战",
    ]
    return {
        "title": "测试专题",
        "role": "计算机系统教授",
        "student": "大二本科生",
        "course_basis": "围绕主题自拟示例讲解",
        "goals": [{"id": f"G{i + 1:02}", "text": f"掌握{t}"} for i, t in enumerate(topics)],
        "course_order": topics,
        "terms": [
            {
                "english": "Cache",
                "chinese": "高速缓存",
                "japanese": "キャッシュ",
                "explanation": "位于 CPU 与主存之间的高速小容量存储器。",
            }
        ],
        "units": [
            {
                "title": t,
                "topics": [t],
                "goal_ids": [f"G{i + 1:02}"],
                "introduce_terms": ["Cache"] if i == 0 else [],
            }
            for i, t in enumerate(topics)
        ],
    }


@pytest.fixture
def publish_env(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path}/publish.db",
        connect_args={"check_same_thread": False, "timeout": 5.0},
    )
    configure_sqlite_engine(engine)
    init_database(engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "MARKDOWN_DIR", tmp_path / "markdown")
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    (tmp_path / "markdown").mkdir(parents=True, exist_ok=True)
    yield sessions, tmp_path
    engine.dispose()


def test_draft_upsert_file_input_finalize_and_cleanup(publish_env):
    sessions, tmp_path = publish_env
    plan = _sample_course_plan()

    with sessions() as db:
        created = CoursePublishService.create_draft(
            db,
            title="测试专题",
            topic_request="讲清楚缓存原理",
            mode="adaptive",
            course_plan=plan,
            source_agent="codex",
        )
        lecture_id = created["lecture_id"]
        assert created["status"] == "draft"
        assert created["total_units"] == 6
        assert len(created["unit_budgets"]) == 6

        unit1_body = (
            "# 测试专题\n\n## 第一单元 问题引入\n\n"
            "Cache（高速缓存，キャッシュ）：位于处理器与内存之间的小容量高速存储器。\n\n"
            + ("我们通过具体访问序列追踪命中与缺失的代价差异。" * 50)
            + "\n\n```interactive-block\n"
            + '{"type":"quiz","question":"越界测试","options":["A","B"],"answer":9}\n'
            + "```\n"
        )
        u1_bad = CoursePublishService.upsert_unit(db, lecture_id, 1, markdown=unit1_body)
        assert u1_bad["ready_to_finalize"] is False
        assert u1_bad["interactive_validation"]["ok"] is False
        assert u1_bad["unit_evaluation"]["passed"] is True

        # Finalize without force must be blocked by quiz error and missing units 2..6.
        blocked = CoursePublishService.finalize_lecture(db, lecture_id)
        assert blocked["finalized"] is False
        assert blocked["missing_units"] == [2, 3, 4, 5, 6]
        assert any(e["code"] == "QUIZ_INVALID_ANSWER" for e in blocked["errors"])

        # Fix unit 1 via markdown_file_path (avoiding JSON double-escaping issues).
        md_file = tmp_path / "unit1_fixed.md"
        md_file.write_text(unit1_body.replace('"answer":9', '"answer":1,"explanation":"B 正确"'), encoding="utf-8")
        u1_ok = CoursePublishService.upsert_unit(db, lecture_id, 1, markdown_file_path=str(md_file))
        assert u1_ok["ready_to_finalize"] is True

        for idx in range(2, 7):
            res = CoursePublishService.upsert_unit(
                db,
                lecture_id,
                idx,
                markdown=f"## 第 {idx} 单元\n\n本单元继续分析 Cache 的设计权衡。",
            )
            assert res["completed_units"] == idx

        finalized = CoursePublishService.finalize_lecture(db, lecture_id, title="缓存专题精讲")
        assert finalized["finalized"] is True
        assert finalized["status"] == "completed"
        assert finalized["title"] == "缓存专题精讲"
        assert not (tmp_path / "markdown" / f"{lecture_id}.draft.json").exists()
        assert (tmp_path / "markdown" / f"{lecture_id}.md").is_file()

        detail = CoursePublishService.get_lecture(db, lecture_id)
        assert detail["status"] == "completed"
        assert len(detail["sections"]) >= 6


def test_trashed_draft_cannot_be_revived_by_late_upsert(publish_env):
    sessions, tmp_path = publish_env
    with sessions() as db:
        draft = CoursePublishService.create_draft(db, title="待删除草稿", topic_request="测试", mode="custom")
        lecture_id = draft["lecture_id"]
        lecture = db.get(Lecture, lecture_id)
        lecture.deleted_at = datetime.now(UTC).replace(tzinfo=None)
        db.commit()

        with pytest.raises(CoursePublishError) as exc_info:
            CoursePublishService.upsert_unit(db, lecture_id, 1, markdown="# 迟到写入")
        assert exc_info.value.code == "LECTURE_TRASHED"
        assert not (tmp_path / "markdown" / f"{lecture_id}.md").exists()


def test_import_and_read_pdf_with_table_and_pagination(publish_env):
    sessions, tmp_path = publish_env
    pdf_path = tmp_path / "course_slides.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Page 1: Linear Algebra Overview")
    p2 = doc.new_page()
    p2.insert_text((72, 72), "Page 2: Matrix Rank and Basis")
    doc.save(pdf_path)
    doc.close()

    first = CoursePublishService.import_and_read_pdf(str(pdf_path), page_start=1, page_end=1)
    assert first["total_pages"] == 2
    assert first["has_more_pages"] is True
    assert "Linear Algebra Overview" in first["content"]
    assert Path(first["pdf_storage_path"]).is_file()

    # Re-reading page 2 using stored path does not duplicate file.
    uploads_before = list((tmp_path / "uploads").glob("*.pdf"))
    second = CoursePublishService.import_and_read_pdf(first["pdf_storage_path"], page_start=2, page_end=2)
    uploads_after = list((tmp_path / "uploads").glob("*.pdf"))
    assert len(uploads_before) == len(uploads_after) == 1
    assert second["has_more_pages"] is False
    assert "Matrix Rank and Basis" in second["content"]


def test_publish_revise_section_backup_rollback_and_feedback(publish_env):
    sessions, tmp_path = publish_env
    original_md = "# 线性代数\n\n## 向量空间\n\n原始向量空间讲解。\n\n## 特征值\n\n原始特征值讲解。"
    with sessions() as db:
        pub = CoursePublishService.publish_lecture(db, title="线性代数", markdown=original_md, source_agent="agy")
        assert pub["published"] is True
        lecture_id = pub["lecture_id"]

        sections = db.query(LectureSection).filter_by(lecture_id=lecture_id).order_by(LectureSection.order).all()
        vec_section = next(s for s in sections if s.title == "向量空间")

        # Add chat and practice feedback
        db.add(ChatHistory(
            lecture_id=lecture_id,
            section_id=vec_section.id,
            section=vec_section.title,
            question="基和维数怎么区分？",
            answer="基是极大线性无关组，维数是基的向量个数。",
        ))
        practice = Practice(lecture_id=lecture_id, status="submitted", total_score=65.0, passed=False, explanation="需巩固")
        db.add(practice)
        db.flush()
        db.add(PracticeQuestion(
            practice_id=practice.id,
            difficulty="medium",
            knowledge_point="向量空间",
            question="写出基的定义",
            reference_answer="线性无关且张成全空间",
            student_answer="忘了",
            score=40.0,
            explanation="缺少线性无关条件",
        ))
        db.commit()

        feedback = CoursePublishService.get_learning_feedback(db, lecture_id)
        assert len(feedback["chats"]) == 1
        assert len(feedback["weak_points"]) == 1
        assert feedback["weak_points"][0]["knowledge_point"] == "向量空间"

        # Single-section revision keeps sibling section verbatim and preserves blank line separator.
        revised = CoursePublishService.revise_lecture(
            db,
            lecture_id,
            markdown="## 向量空间\n\n升级版向量空间讲解，重点区分基与维数。",
            section_id=vec_section.id,
        )
        assert revised["revised"] is True
        assert revised["lifecycle_revision"] == 1
        updated_md = (tmp_path / "markdown" / f"{lecture_id}.md").read_text(encoding="utf-8")
        assert "升级版向量空间讲解" in updated_md
        assert "升级版向量空间讲解，重点区分基与维数。\n\n## 特征值\n" in updated_md
        assert "原始特征值讲解。" in updated_md
        assert "原始向量空间讲解。" not in updated_md

        # Rollback restores original verbatim.
        rolled = CoursePublishService.rollback_lecture_revision(db, lecture_id)
        assert rolled["rolled_back"] is True
        assert rolled["lifecycle_revision"] == 2
        restored_md = (tmp_path / "markdown" / f"{lecture_id}.md").read_text(encoding="utf-8")
        assert restored_md == original_md

        # Profile update requires evidence summary.
        with pytest.raises(CoursePublishError):
            CoursePublishService.update_student_profile_from_evidence(db, {}, "")
        updated_profile = CoursePublishService.update_student_profile_from_evidence(
            db,
            {
                "mastered": ["矩阵乘法"],
                "weak": ["向量空间的基"],
                "misconceptions": ["混淆基与维数"],
                "learning_style": "几何直观",
                "preferred_examples": "二维平面例子",
                "difficulty": "进阶",
                "teaching_speed": "适中",
            },
            evidence_summary="课后练习第 1 题得分 40，课堂追问基与维数区分",
        )
        assert updated_profile["updated"] is True
        assert db.query(StudentProfile).count() == 1


def test_create_draft_aligns_title_with_course_plan_and_exposes_expected_h1(publish_env):
    sessions, _ = publish_env
    plan = _sample_course_plan()  # plan["title"] == "测试专题"
    with sessions() as db:
        draft = CoursePublishService.create_draft(
            db,
            title="与计划不同的外层标题",
            topic_request="讲清楚缓存原理",
            mode="adaptive",
            course_plan=plan,
            source_agent="codex",
        )
        assert draft["title"] == "测试专题"
        assert draft["expected_h1"] == "# 测试专题"
        row = db.get(Lecture, draft["lecture_id"])
        assert row.title == "测试专题"

        u1 = CoursePublishService.upsert_unit(
            db,
            draft["lecture_id"],
            1,
            markdown=f"{draft['expected_h1']}\n\n## 第一单元\n\n"
            "Cache（高速缓存，キャッシュ）：高速小容量存储器。\n\n"
            + ("内容正文说明缓存命中与缺失机制。" * 60),
        )
        assert u1["unit_evaluation"]["breakdown"]["structure"] == 1.0
