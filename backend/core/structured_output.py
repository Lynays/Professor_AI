import json
import re
from fastapi import HTTPException
from pydantic import BaseModel, ValidationError


class StructuredOutputError(HTTPException):
    """The model returned content that failed parsing or schema validation."""

    def __init__(self):
        super().__init__(502, "AI 返回的数据格式无效，请重试")


def parse_output(result, schema):
    """Validate AI results before any application write."""
    try:
        value = getattr(result, "pydantic", None)
        if value is not None:
            return schema.model_validate(value.model_dump())
        value = getattr(result, "json_dict", None)
        if value is not None:
            return schema.model_validate(value)
        if isinstance(result, dict):
            return schema.model_validate(result)
        # CrewAI's LiteAgentOutput is itself a BaseModel; unwrap it first.
        if isinstance(result, BaseModel) and not hasattr(result, "raw"):
            return schema.model_validate(result.model_dump())
        raw = getattr(result, "raw", str(result)).strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw).strip()
        return schema.model_validate(json.loads(raw))
    except (ValidationError, ValueError, TypeError) as exc:
        raise StructuredOutputError() from exc
