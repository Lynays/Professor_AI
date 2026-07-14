from pathlib import Path
import re

from backend.database.models import LectureSection


class MarkdownService:

    @staticmethod
    def save_markdown(path, markdown):

        Path(path).write_text(

            markdown,

            encoding="utf-8"

        )

    @staticmethod
    def split_sections(markdown):

        pattern = r'^(#{1,6})\s+(.*)$'

        sections = []

        current = None

        order = 0

        for line in markdown.splitlines():

            m = re.match(pattern, line)

            if m:

                if current:

                    sections.append(current)

                order += 1

                current = {

                    "title": m.group(2),

                    "level": len(m.group(1)),

                    "order": order,

                    "content": ""

                }

            elif current:

                current["content"] += line + "\n"

        if current:

            sections.append(current)

        return sections

    @staticmethod
    def save_sections(

        db,

        lecture_id,

        markdown

    ):
        db.query(

            LectureSection

        ).filter(

            LectureSection.lecture_id == lecture_id

        ).delete()

        sections = MarkdownService.split_sections(

            markdown

        )

        for sec in sections:

            db.add(

                LectureSection(

                    lecture_id=lecture_id,

                    title=sec["title"],

                    level=sec["level"],

                    order=sec["order"],

                    content=sec["content"]

                )

            )

        db.commit()