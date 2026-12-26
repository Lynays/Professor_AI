import json
from pathlib import Path

from fastapi import HTTPException
from backend.teaching_templates.models import TeachingSpec

PREFIX = "[PROFESSORAI_TEACHING_TEMPLATE_V1]\n"
SNAPSHOT_PREFIX = "[PROFESSORAI_TEACHING_SNAPSHOT_V1]\n"
CATALOG = Path(__file__).resolve().parents[2] / "shared" / "teaching-templates.json"
UNIVERSAL = CATALOG.with_name("universal-teaching.json")
WEB_UNIVERSAL = CATALOG.with_name("universal-teaching-v2.json")


def _custom_spec(prompt: str) -> TeachingSpec:
    # Custom courses store plain text, not a versioned template envelope.
    return TeachingSpec(version=2, raw_request=prompt)


def universal_spec(request: str, *, web=False) -> TeachingSpec:
    if not request.strip():
        raise HTTPException(422, "请输入学习主题或课程要求")
    data = json.loads((WEB_UNIVERSAL if web else UNIVERSAL).read_text(encoding="utf-8"))
    return TeachingSpec.model_validate({**data, "raw_request": request, "additional_request": request.strip()})


def resolve_request(prompt: str) -> TeachingSpec:
    """Admission resolves only known templates; the resulting snapshot is immutable per job."""
    # Browser FormData normalizes string line endings to CRLF; httpx does not.
    transport_prompt = prompt.replace("\r\n", "\n")
    if not transport_prompt.startswith(PREFIX):
        return _custom_spec(prompt)
    try:
        selection = json.loads(transport_prompt[len(PREFIX):])
        if set(selection) != {"template_id", "template_version", "request"} or not isinstance(selection["request"], str):
            raise ValueError("Invalid template selection")
        version = selection["template_version"]
        if type(version) is not int:
            raise ValueError("Invalid template version")
        if selection["template_id"] == "universal-teaching":
            # Both browser selectors admit a new course. Recovery reads the
            # saved spec directly, without reinterpreting a v1 snapshot.
            if version not in (1, 2):
                raise ValueError("Unsupported template version")
            return universal_spec(selection["request"], web=True)
        template = next(t for t in json.loads(CATALOG.read_text()) if t["id"] == selection["template_id"])
        if version != template["version"]:
            raise ValueError("Unsupported template version")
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
    return _custom_spec(prompt)
