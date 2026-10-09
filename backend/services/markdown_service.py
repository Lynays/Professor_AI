from pathlib import Path
from markdown_it import MarkdownIt
from backend.database.models import LectureSection


class MarkdownService:
    @staticmethod
    def save_markdown(path, markdown):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(path).with_suffix(".tmp")
        temporary.write_text(markdown, encoding="utf-8")
        temporary.replace(path)

    @staticmethod
    def split_sections(markdown):
        tokens = MarkdownIt().parse(markdown)
        lines = markdown.splitlines(keepends=True)
        headings = []
        for index, token in enumerate(tokens):
            if token.type == "heading_open":
                inline = tokens[index + 1]
                title = "".join(t.content for t in (inline.children or [])
                                if t.type in ("text", "code_inline", "math_inline", "html_inline"))
                headings.append((token, title or inline.content))
        sections = []
        for index, (token, title) in enumerate(headings):
            start = token.map[1]
            end = headings[index + 1][0].map[0] if index + 1 < len(headings) else len(lines)
            sections.append({"title": title, "level": int(token.tag[1:]),
                             "order": index + 1, "content": "".join(lines[start:end])})
        return sections

    @staticmethod
    def save_sections(db, lecture_id, markdown):
        db.query(LectureSection).filter_by(lecture_id=lecture_id).delete()
        for section in MarkdownService.split_sections(markdown):
            db.add(LectureSection(lecture_id=lecture_id, **section))
        db.flush()
