from datetime import datetime, UTC

from sqlalchemy import Column
from sqlalchemy import Integer
from sqlalchemy import String
from sqlalchemy import Text
from sqlalchemy import Boolean
from sqlalchemy import DateTime
from sqlalchemy import Float, ForeignKey
from sqlalchemy import text

from backend.database.db import Base


class Settings(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True)

    api_key = Column(Text)

    model_name = Column(String(128))

    use_local_model = Column(Boolean, default=False)
    provider = Column(String(20))


class Lecture(Base):
    __tablename__ = "lectures"

    id = Column(Integer, primary_key=True)

    title = Column(String(255))

    prompt = Column(Text)

    status = Column(String(20), default="completed")
    error = Column(Text)
    review_warning = Column(Text, nullable=True)

    markdown_path = Column(Text)

    pdf_path = Column(Text)

    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

    archived_at = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True)
    lifecycle_revision = Column(Integer, nullable=False, default=0, server_default=text("0"))
    source_type = Column(String(20), nullable=False, default="web", server_default=text("'web'"))
    source_agent = Column(String(64), nullable=True)


class ChatHistory(Base):
    __tablename__ = "chat_history"

    id = Column(Integer, primary_key=True)

    lecture_id = Column(Integer)

    section = Column(String(255))
    section_id = Column(Integer, nullable=True)
    visual_context = Column(Text, nullable=True)

    question = Column(Text)

    answer = Column(Text)

    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

    status = Column(String(20))


    updated_at = Column(DateTime)

    markdown = Column(Text)


class ChatRequestRecord(Base):
    __tablename__ = "chat_requests"

    lecture_id = Column(Integer, ForeignKey("lectures.id"), primary_key=True)
    request_id = Column(String(128), primary_key=True)
    digest = Column(String(64), nullable=False)
    owner = Column(String(32))
    lease_until = Column(Float)
    chat_id = Column(Integer, ForeignKey("chat_history.id"))


class Profile(Base):
    __tablename__ = "profile"

    id = Column(Integer, primary_key=True)

    nickname = Column(String(64))

    major = Column(String(128))

    language = Column(String(32))

    difficulty = Column(String(32))

    learning_style = Column(String(64))

    strengths = Column(Text)

    weaknesses = Column(Text)

    updated_at = Column(DateTime, default=lambda: datetime.now(UTC))

class LectureSection(Base):

    __tablename__ = "lecture_sections"

    id = Column(Integer, primary_key=True)

    lecture_id = Column(

        Integer,

        ForeignKey("lectures.id")

    )

    title = Column(Text)

    level = Column(Integer)

    order = Column(Integer)

    content = Column(Text)

class Practice(Base):

    __tablename__ = "practice"

    id = Column(Integer, primary_key=True)

    lecture_id = Column(Integer)

    status = Column(String(20), default="generated")
    explanation = Column(Text)

    total_score = Column(Float, default=0)

    passed = Column(Boolean, default=False)

    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

class StudentProfile(Base):

    __tablename__ = "student_profile"

    id = Column(Integer, primary_key=True)

    mastered = Column(Text)

    weak = Column(Text)

    misconceptions = Column(Text)

    learning_style = Column(Text)

    preferred_examples = Column(Text)

    difficulty = Column(Text)

    teaching_speed = Column(Text)

    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC)
    )
class PracticeQuestion(Base):

    __tablename__ = "practice_questions"

    id = Column(Integer, primary_key=True, index=True)

    practice_id = Column(
        Integer,
        ForeignKey("practice.id"),
        nullable=False
    )

    difficulty = Column(String(20), nullable=False)

    knowledge_point = Column(Text)

    question = Column(Text, nullable=False)

    reference_answer = Column(Text)

    student_answer = Column(Text)

    score = Column(Float)

    explanation = Column(Text)

class GenerationTask(Base):
    __tablename__ = "generation_tasks"
    id = Column(String(36), primary_key=True)
    lecture_id = Column(Integer, ForeignKey("lectures.id"))
    status = Column(String(20), default="queued")
    error = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))
