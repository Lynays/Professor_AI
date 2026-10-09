import json
from pathlib import Path

from fastapi import HTTPException
from backend.teaching_templates.models import TeachingSpec

PREFIX = "[PROFESSORAI_TEACHING_TEMPLATE_V1]\n"
SNAPSHOT_PREFIX = "[PROFESSORAI_TEACHING_SNAPSHOT_V1]\n"
CATALOG = Path(__file__).resolve().parents[2] / "shared" / "teaching-templates.json"
UNIVERSAL = CATALOG.with_name("universal-teaching.json")


def universal_spec(request: str) -> TeachingSpec:
    if not request.strip():
        raise HTTPException(422, "请输入学习主题或课程要求")
    data = json.loads(UNIVERSAL.read_text(encoding="utf-8"))
    return TeachingSpec.model_validate({**data, "raw_request": request, "additional_request": request.strip()})


def resolve_request(prompt: str) -> TeachingSpec:
    """Admission resolves only known templates; the resulting snapshot is immutable per job."""
    # Browser FormData normalizes string line endings to CRLF; httpx does not.
    transport_prompt = prompt.replace("\r\n", "\n")
    if not transport_prompt.startswith(PREFIX):
        return TeachingSpec(raw_request=prompt)
    try:
        selection = json.loads(transport_prompt[len(PREFIX):])
        if set(selection) != {"template_id", "template_version", "request"} or not isinstance(selection["request"], str):
            raise ValueError("Invalid template selection")
        if selection["template_id"] == "universal-teaching":
            template = json.loads(UNIVERSAL.read_text(encoding="utf-8"))
        else:
            template = next(t for t in json.loads(CATALOG.read_text()) if t["id"] == selection["template_id"])
        if type(selection["template_version"]) is not int or selection["template_version"] != template["version"]:
            raise ValueError("Unsupported template version")
        if template.get("adaptive"):
            return universal_spec(selection["request"])
        spec = TeachingSpec.model_validate(template)
        spec.additional_request = selection["request"].strip()
        spec.raw_request = json.dumps(template, ensure_ascii=False) + "\n本次补充要求：\n" + spec.additional_request
        return spec
    except (ValueError, TypeError, KeyError, StopIteration) as exc:
        raise HTTPException(422, "教学模板无效或版本已更新，请刷新页面重新选择") from exc


def course_prompt(spec: TeachingSpec) -> str:
    return spec.raw_request if spec.id == "custom" else SNAPSHOT_PREFIX + spec.model_dump_json()


def course_spec(prompt: str) -> TeachingSpec:
    """Read the stored snapshot, never reinterpret a course with the latest template."""
    prompt = prompt or ""
    if prompt.startswith(SNAPSHOT_PREFIX):
        return TeachingSpec.model_validate_json(prompt[len(SNAPSHOT_PREFIX):])
    return TeachingSpec(raw_request=prompt)
