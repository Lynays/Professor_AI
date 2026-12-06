from pathlib import Path
from fastapi import HTTPException
from backend.config import BASE_DIR


def resolve_legacy_path(value):
    path = Path(value)
    if path.is_absolute():
        return path
    return BASE_DIR.parent / path


def read_markdown(lecture):
    if not lecture or not lecture.markdown_path:
        raise HTTPException(409, "课程讲义尚未生成")
    try:
        return resolve_legacy_path(lecture.markdown_path).read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise HTTPException(404, "讲义文件不存在") from exc


def pdf_url(lecture):
    return f"/api/lecture/{lecture.id}/pdf" if lecture.pdf_path else None


def pdf_name(lecture):
    if not lecture.pdf_path:
        return None
    name = Path(str(lecture.pdf_path).replace("\\", "/")).name
    return name.split("_", 1)[1] if "_" in name else name
