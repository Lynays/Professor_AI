from pathlib import Path
from backend.database.models import LectureSection
from backend.services.visual_blocks import TeachingMarkdown


class MarkdownService:
    @staticmethod
    def save_markdown(path, markdown):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(path).with_suffix(".tmp")
        temporary.write_text(markdown, encoding="utf-8")
        temporary.replace(path)

    @staticmethod
    def split_sections(markdown):
        return TeachingMarkdown(markdown).sections()

    @staticmethod
    def save_sections(db, lecture_id, markdown):
        db.query(LectureSection).filter_by(lecture_id=lecture_id).delete(synchronize_session="fetch")
        for section in MarkdownService.split_sections(markdown):
            db.add(LectureSection(lecture_id=lecture_id, **section))
        db.flush()
