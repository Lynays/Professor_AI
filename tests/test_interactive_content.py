"""Tests for dual-track interactive content filtering, prompt injection, and validation compatibility."""
from backend.core.interactive_guide import interactive_instructions, strip_interactive_blocks
from backend.runtime.agent_runtime import AgentRuntime
from backend.services.markdown_service import MarkdownService
from backend.teaching_templates.registry import PREFIX, resolve_request
from backend.teaching_templates.writer import character_count, terminology_issues
import json


SAMPLE_INTERACTIVE_MD = """# 测试课程

正文讲解内容包含汉字与 123。

```interactive-block
{"type":"flow","title":"流程","steps":[{"label":"Projection 内部演示"}]}
```

```interactive-visual
<!-- title: 椭圆演示 | canvas: dark -->
<style>
  .box { color: #343d36; }
</style>
<div class="viz-root">
  <svg viewBox="0 0 400 200"></svg>
</div>
<script>
// # 这不是 Markdown 标题
const Projection = 42;
</script>
```

```python
# 普通代码块应当保留
def area(x, y):
    return 4 * x * y
```

## 第二节

继续讲解核心概念。
"""


def test_strip_interactive_blocks_preserves_prose_and_regular_code():
    cleaned = strip_interactive_blocks(SAMPLE_INTERACTIVE_MD)
    assert "正文讲解内容包含汉字与 123" in cleaned
    assert "def area(x, y):" in cleaned
    assert "继续讲解核心概念" in cleaned
    assert "interactive-block" not in cleaned
    assert "interactive-visual" not in cleaned
    assert "const Projection = 42" not in cleaned
    assert "#343d36" not in cleaned


def test_strip_interactive_blocks_handles_tilde_alias_and_unclosed_fence():
    text = "前文。\n~~~interactive\n<div>未闭合的交互块"
    assert strip_interactive_blocks(text) == "前文。\n"


def test_character_count_and_terminology_ignore_interactive_widgets():
    prose = "# 关系代数核心操作入门\n\n**Relation（关系，関係）**：由属性与元组构成的表。\n\n正文讲解。"
    with_widgets = (
        prose
        + "\n\n```interactive-visual\n<svg><text>Projection Selection Join 1234567890</text></svg>\n```"
        + "\n\n```interactive-block\n{\"type\":\"bars\",\"items\":[{\"label\":\"Projection\",\"value\":90}]}\n```"
    )
    assert character_count(with_widgets) == character_count(prose)
    spec = resolve_request(
        PREFIX + json.dumps({"template_id": "relational-algebra", "template_version": 1, "request": ""}, ensure_ascii=False)
    )
    assert terminology_issues(with_widgets, spec) == []
    assert terminology_issues(prose + "\n\n这里未定义直接提 Projection。", spec)


def test_markdown_section_split_ignores_hashes_inside_interactive_fences():
    sections = MarkdownService.split_sections(SAMPLE_INTERACTIVE_MD)
    assert [s["title"] for s in sections] == ["测试课程", "第二节"]


def test_agent_runtime_injects_interactive_instructions_only_for_lecture_and_qa():
    runtime = AgentRuntime()
    _, lecture_prompt = runtime._prepare(
        "write-lecture",
        {"student_profile": "{}"},
        context={},
        schema=None,
    )
    assert "interactive-block" in lecture_prompt
    assert "interactive-visual" in lecture_prompt

    _, qa_prompt = runtime._prepare(
        "answer-question",
        {
            "lecture_content": "# 课",
            "section_title": "全课",
            "chat_history": "[]",
            "question": "为什么",
        },
        context={},
        schema=None,
    )
    assert "interactive-block" in qa_prompt
    assert "interactive-visual" in qa_prompt

    assert interactive_instructions("understand-request") == ""
    assert interactive_instructions("generate-practice") == ""
