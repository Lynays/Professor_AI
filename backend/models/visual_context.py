"""The public visual citation protocol. Only the server supplies derived readings."""
import json
import math
from pathlib import Path
from typing import Annotated, Literal
import sys

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

LIMITS = json.loads((Path(__file__).resolve().parents[2] / "shared/visual-state-limits.json").read_text())
ELLIPSE = "ellipse-rectangle-v1"


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class LectureSource(StrictModel):
    kind: Literal["lecture"]
    block_id: str = Field(min_length=1, max_length=128)


class AssistantSource(StrictModel):
    kind: Literal["assistant"]
    block_id: str = Field(min_length=1, max_length=128)
    chat_id: int = Field(gt=0)


Source = Annotated[LectureSource | AssistantSource, Field(discriminator="kind")]


class Slider(StrictModel):
    mode: Literal["slider"]
    x: float = Field(ge=0.2, le=3.95, multiple_of=0.01)

    @model_validator(mode="after")
    def check_step(self):
        if self.x != round(self.x, 2):
            raise ValueError("半宽必须按 0.01 取值")
        return self


class Maximum(StrictModel):
    mode: Literal["maximum"]


class Citation(StrictModel):
    version: Literal[1]
    source: Source

    @model_validator(mode="before")
    @classmethod
    def strict_version(cls, value):
        if isinstance(value, dict) and type(value.get("version")) is not int:
            raise ValueError("无效的图解协议版本")
        return value


class TemplateCitation(Citation):
    kind: Literal["template"]
    template: Literal["ellipse-rectangle-v1"]
    selection: Annotated[Slider | Maximum, Field(discriminator="mode")]


ShortText = Annotated[str, Field(max_length=LIMITS["text"])]
def finite_integer(value: int) -> int:
    if abs(value) > sys.float_info.max:
        raise ValueError("读数超出有限数值范围")
    return value


Scalar = bool | Annotated[int, AfterValidator(finite_integer)] | float | ShortText
Reading = Scalar | Annotated[list[Scalar], Field(max_length=LIMITS["array"])]
Key = Annotated[str, Field(min_length=1, max_length=LIMITS["key"])]
Readings = Annotated[dict[Key, Reading], Field(max_length=LIMITS["fields"])]


class SandboxState(StrictModel):
    summary: str = Field(min_length=1, max_length=LIMITS["summary"])
    params: Readings
    metrics: Readings

    @model_validator(mode="after")
    def validate_frame(self):
        if not self.summary.strip():
            raise ValueError("图解摘要不能为空")
        if len(self.model_dump_json().encode("utf-8")) > LIMITS["bytes"]:
            raise ValueError("图解读数过长")
        return self


class SandboxCitation(Citation):
    kind: Literal["sandbox_state"]
    state: SandboxState


VisualContext = Annotated[TemplateCitation | SandboxCitation, Field(discriminator="kind")]


def normalized_context(context: VisualContext):
    data = context.model_dump()
    if isinstance(context, TemplateCitation):
        maximum = isinstance(context.selection, Maximum)
        x = 2 * math.sqrt(2) if maximum else context.selection.x
        y = math.sqrt(2) if maximum else 2 * math.sqrt(1 - x * x / 16)
        area = 16 if maximum else 4 * x * y
        data["provenance"] = "模板已复算"
        data["at_exact_maximum"] = maximum
        data["interpretation"] = (
            "点击定位，半宽恰为 2√2，面积恰好为 16。"
            if maximum else
            f"手动半宽 {x:.2f}，实际面积约 {area:.9f}，严格小于 16。界面显示 {area:.3f} 是三位小数舍入结果。"
        )
        data["metrics"] = {"x": x, "y": y, "area": area}
        mode = "已定位最大值" if maximum else f"手动半宽 {x:.3f}"
        data["summary"] = f"椭圆内接矩形 · {mode} · 面积 {area:.3f}"
    else:
        data["provenance"] = "图界面上报"
        data["summary"] = context.state.summary
    return data
