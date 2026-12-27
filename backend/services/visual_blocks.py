"""Markdown source positions shared by storage, citation lookup and chat context."""
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from functools import cached_property
import hashlib
import json
import re

from markdown_it import MarkdownIt
from mdit_py_plugins.dollarmath import dollarmath_plugin

from backend.config import settings
from backend.core.interactive_guide import INTERACTIVE_FENCES
from backend.models.visual_context import ELLIPSE
from backend.services.footnote_labels import gfm_footnote_labels


@dataclass(frozen=True)
class Heading:
    start: int  # One-based source line, including setext headings.
    body_start: int  # Zero-based slice after the heading.
    title: str
    level: int


def headings_in(tokens):
    headings = []
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            inline = tokens[index + 1]
            title = "".join(t.content for t in inline.children or []
                            if t.type in ("text", "code_inline", "math_inline", "html_inline"))
            headings.append(Heading(token.map[0]+1, token.map[1], title or inline.content, int(token.tag[1:])))
    return headings


def visual_tokens(tokens):
    return [t for t in tokens if t.type == "fence" and t.info.strip()
            and t.info.split()[0].lower() in INTERACTIVE_FENCES]


def fence_kind(token):
    """Classify an interactive fence, including the original dual-purpose language."""
    lang = token.info.split()[0].lower()
    native = lang == "interactive-block" or (lang == "interactive" and token.content.lstrip().startswith("{"))
    return "block" if native else "visual"


def markdown_tokens(markdown):
    parser = MarkdownIt().enable("table").use(dollarmath_plugin)
    if "[^" in markdown:
        parser.use(gfm_footnote_labels)
    # A final LF lets the validator distinguish implicit from explicit fence closes.
    return parser.parse(markdown if markdown.endswith(("\r", "\n")) else markdown + "\n")


def count_characters(markdown, tokens):
    """Keep ordinary code and headings, excluding only widgets and comments."""
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for fence in visual_tokens(tokens):
        start, end = fence.map
        lines[start:end] = [""] * (end - start)
    text = re.sub(r"<!--.*?-->", "", "\n".join(lines), flags=re.S)
    return len(re.findall(r"[\u3400-\u9fffA-Za-z0-9]", text))


def document_tokens(parser, source):
    """Keep source maps while following the same named definitions as remark-gfm."""
    parser.use(gfm_footnote_labels)
    return visible_tokens(parser.parse(source))


def visible_tokens(tokens):
    body, definitions, note_fences = [], {}, []
    stack = [body]
    for token in tokens:
        if token.type == "footnote_reference_open":
            note = []
            definitions.setdefault(token.meta["label"].casefold(), note)
            stack.append(note)
        elif token.type == "footnote_reference_close":
            note_fences.extend(visual_tokens(stack.pop()))
        else:
            stack[-1].append(token)

    # Only referenced notes are rendered. Their headings never become course sections.
    fences = visual_tokens(body)
    pending = [body]
    while pending:
        for token in pending.pop():
            for child in token.children or ():
                if child.type == "footnote_ref":
                    note = definitions.pop(child.meta["label"].casefold(), None)
                    if note:
                        fences.extend(visual_tokens(note))
                        pending.append(note)
    visible = {token.map[0] for token in fences}
    hidden = [tuple(token.map) for token in note_fences if token.map[0] not in visible]
    return headings_in(body), fences, hidden


# Match complete strings before commas so quoted punctuation is never modified.
_TRAILING_COMMA = re.compile(r'("(?:[^"\\]|\\.)*")|,[ \t\r\n]*(?=[}\]])')


def invalid_json_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def native_metadata(code):
    text = code.strip().removeprefix("\ufeff").strip()
    try:
        item = json.loads(text, parse_constant=invalid_json_constant)
    except (ValueError, RecursionError):
        try:
            item = json.loads(_TRAILING_COMMA.sub(lambda m: m[1] or "", text), parse_constant=invalid_json_constant)
        except (ValueError, RecursionError):
            item = None
    if isinstance(item, dict):
        if str(item.get("type")).strip().lower() == "experiment" and item.get("template") == ELLIPSE:
            return "椭圆内接矩形", ELLIPSE
        if isinstance(item.get("title"), str):
            return item["title"][:80], None
    return "交互图解", None


@dataclass(frozen=True)
class Fence:
    start: int
    end: int
    kind: str
    code: str
    identity_index: int | str
    title: str
    template: str | None


class TeachingMarkdown:
    def __init__(self, markdown):
        self.text = markdown.replace("\r\n", "\n").replace("\r", "\n")
        self.lines = self.text.split("\n")
        parser = MarkdownIt().enable("table").use(dollarmath_plugin)
        tokens = parser.parse(self.text)
        self.previous_tokens = tokens if "[^" in self.text else None
        self.hidden_fences = []
        if self.previous_tokens is None:
            self.headings, fences = headings_in(tokens), visual_tokens(tokens)
        else:
            self.headings, fences, self.hidden_fences = document_tokens(parser, self.text)
        self.starts = [h.start for h in self.headings]
        previous_ordinals = {t.map[0]: i for i, t in enumerate(visual_tokens(self.previous_tokens or []))}
        self.fences = []
        for i, token in enumerate(sorted(fences, key=lambda t: t.map[0])):
            code = token.content.removesuffix("\n")
            kind = fence_kind(token)
            if kind == "block":
                title, template = native_metadata(code)
            else:
                match = re.match(r"\s*<!--\s*title:\s*([^|\n]*?)(?:\||-->)", code, re.I)
                title, template = match[1].strip()[:80] if match else "交互图解", None
            ordinal = previous_ordinals.get(token.map[0], f"footnote-{token.map[0]+1}") if self.previous_tokens is not None else i
            self.fences.append(Fence(token.map[0]+1, token.map[1], kind,
                                     code, ordinal, title, template))

    def _section_rows(self, headings):
        for i, h in enumerate(headings):
            end = headings[i+1].start - 1 if i+1 < len(headings) else len(self.lines)
            body = self.lines[h.body_start:end]
            content = "\n".join(body) + ("\n" if body and end < len(self.lines) else "")
            yield h.start, (h.level, h.title, content)

    def sections(self):
        return [dict(title=title, level=level, order=i, content=body)
                for i, (_, (level, title, body)) in enumerate(self._section_rows(self.headings), 1)]

    def section_ids(self, sections):
        """Align against known parser generations. Only unique evidence survives partial matches."""
        stored = sorted(sections, key=lambda s: s.order)
        if not stored:
            return {}
        signatures = [(s.level, s.title, s.content.replace("\r\n", "\n").replace("\r", "\n") if s.content is not None else None)
                      for s in stored]
        def generations():
            yield self.headings
            if self.previous_tokens is not None:
                yield headings_in(self.previous_tokens)
            yield headings_in(MarkdownIt().parse(self.text))
        candidates = defaultdict(set)
        current_lines = set(self.starts)
        for headings in generations():
            rows = list(self._section_rows(headings))
            if [signature for _, signature in rows] == signatures:
                return {line: s.id for (line, _), s in zip(rows, stored) if line in current_lines}
            for line, signature in rows:
                candidates[signature].add(line)
        ids = defaultdict(set)
        for signature, section in zip(signatures, stored):
            ids[signature].add(section.id)
        by_line = defaultdict(set)
        for signature, lines in candidates.items():
            if len(lines) == 1 and len(ids[signature]) == 1:
                line = next(iter(lines))
                if line in current_lines:
                    by_line[line].update(ids[signature])
        return {line: next(iter(values)) for line, values in by_line.items() if len(values) == 1}

    def scoped_content(self, section_id, section_ids):
        for index, h in enumerate(self.headings):
            if section_ids.get(h.start) == section_id:
                end = next((n.start-1 for n in self.headings[index+1:] if n.level <= h.level), len(self.lines))
                return "\n".join(self.lines[h.start-1:end]), h.title
        return None

    def manifest(self, lecture_id, *, sections=(), section_ids=None, chat=None, chat_sections=None):
        if chat and self.fences:
            # A replay retains its original manifest. A reopened lecture or new
            # citation must instead bind the source to the current outline.
            chat_section = chat.section_id
            if chat_sections is not None:
                if chat_section is None:
                    if chat.section != "全课问答":
                        return []
                else:
                    chat_section = chat_sections.resolve(chat)
                    if chat_section is None:
                        return []  # Unresolved scoped replies must not become whole-course citations.
        if section_ids is None:
            section_ids = self.section_ids(sections)
        blocks = []
        for fence in self.fences:
            origin = "assistant" if chat else "lecture"
            record_id = chat.id if chat else lecture_id
            identity = json.dumps([lecture_id, origin, record_id, fence.identity_index, fence.kind, fence.code],
                                  ensure_ascii=False, separators=(",", ":"))
            source = dict(kind=origin, block_id=hashlib.sha256(identity.encode()).hexdigest())
            heading = bisect_right(self.starts, fence.start)
            section_id = section_ids.get(self.starts[heading-1]) if heading else None
            if chat:
                source["chat_id"] = chat.id
                section_id = chat_section
            blocks.append(dict(source=source, section_id=section_id, start_line=fence.start,
                               end_line=fence.end, kind=fence.kind, template=fence.template))
        return blocks

    def for_prompt(self):
        lines = self.lines.copy()
        replacements = [(f.start-1, f.end, [f"〔图解 · {f.title}〕"]) for f in self.fences]
        replacements.extend((start, end, []) for start, end in self.hidden_fences)
        for start, end, replacement in sorted(replacements, reverse=True):
            lines[start:end] = replacement
        return "\n".join(lines)


class ChatSections:
    """Current section identity for chat history and assistant figures, scoped to one read."""

    PATH_PREFIX = "<!-- professor-ai:section-path -->\n"

    def __init__(self, lecture, sections):
        self.lecture = lecture
        self.ids = defaultdict(list)
        parents = []
        paths = {}
        for section in sections:
            self.ids[section.title].append(section.id)
            while parents and parents[-1].level >= section.level:
                parents.pop()
            parents.append(section)
            paths[section.id] = "\n".join(f"{'#' * s.level} {s.title}" for s in parents)
        # Rollback can reuse both an ID and a title without making a backup.
        # For repeated titles keep only the heading trail in ChatHistory.markdown.
        # Even the trail may repeat, in which case it is local to this revision.
        counts = Counter(paths.values())
        self.snapshots = {}
        for ids in self.ids.values():
            if len(ids) < 2:
                continue
            for section_id in ids:
                path = paths[section_id]
                if counts[path] > 1:
                    path = f"<!-- revision {lecture.lifecycle_revision} section {section_id} -->\n{path}"
                self.snapshots[section_id] = self.PATH_PREFIX + path
        self.by_snapshot = {path: key for key, path in self.snapshots.items()}
        self._counts = {}

    @cached_property
    def revisions(self):
        if not self.lecture.lifecycle_revision:
            return []
        key = self.lecture.id
        paths = (settings.MARKDOWN_DIR / "revisions").glob(f"{key}_*.md")
        try:
            return sorted(((datetime.strptime(p.stem, f"{key}_%Y%m%dT%H%M%S%fZ"), p)
                           for p in paths), reverse=True)
        except (OSError, ValueError):
            return []

    @property
    def can_match_unmarked_duplicates(self):
        # Rollback increments the revision without saving a backup. If the
        # timeline is incomplete, an old ID and repeated title prove nothing.
        return self.lecture.lifecycle_revision <= len(self.revisions)

    def cutoff(self, title, oldest):
        # Each backup describes the outline immediately before its UTC timestamp.
        # A missing or repeated title breaks continuity even if SQLite reused its ID.
        for boundary, path in self.revisions:
            if oldest >= boundary:
                break
            if len(self.ids[title]) != 1:
                return boundary
            if path not in self._counts:
                try:
                    old = TeachingMarkdown(path.read_text(encoding="utf-8"))
                    self._counts[path] = Counter(h.title for h in old.headings)
                except (OSError, ValueError):
                    self._counts[path] = Counter()
            if self._counts[path][title] != 1:
                return boundary
        return None

    def resolve(self, chat):
        ids = self.ids[chat.section]
        if not ids or chat.lecture_id != self.lecture.id:
            return None
        if (chat.markdown or "").startswith(self.PATH_PREFIX):
            section_id = self.by_snapshot.get(chat.markdown)
            return section_id if section_id in ids else None
        if len(ids) > 1 and not self.can_match_unmarked_duplicates:
            return None
        if not self.revisions or (chat.created_at and chat.created_at >= self.revisions[0][0]):
            return chat.section_id if chat.section_id in ids else None
        if chat.created_at and self.cutoff(chat.section, chat.created_at) is None:
            return ids[0]
        return None


def chat_detail(chat, chat_sections=None):
    return dict(chat_id=chat.id, question=chat.question, answer=chat.answer, section_id=chat.section_id,
                visual_context=json.loads(chat.visual_context) if chat.visual_context else None,
                visual_blocks=TeachingMarkdown(chat.answer or "").manifest(
                    chat.lecture_id, chat=chat, chat_sections=chat_sections))
