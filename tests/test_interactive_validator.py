"""Unit tests for dual-track interactive content static validation."""
import json

import pytest

from backend.models.visual_context import LIMITS
from backend.services.interactive_validator import validate_markdown_content
from backend.services.visual_blocks import markdown_tokens


def test_valid_track_a_and_track_b_pass_cleanly():
    markdown = """# 算法入门

## 第一节 流程与自测

```interactive-block
{"type":"flow","title":"请求链路","steps":[{"label":"输入 URL","detail":"解析协议与主机"},{"label":"发起连接"}]}
```

```interactive-block
{"type":"bars","title":"核心重点","caption":"示例权重","items":[{"label":"时间复杂度","value":90},{"label":"空间复杂度","level":"重要"}]}
```

```interactive-block
{"type":"compare","title":"结构对比","groups":[{"title":"进程 A","items":[{"label":"线程 1"}]}],"tabs":[{"label":"同步","points":["阻塞等待"]}]}
```

```interactive-block
{"type":"stepper","title":"推导","steps":[{"title":"第一步","highlight":"$x^2=4$","content":"开平方"}]}
```

```interactive-block
{"type":"quiz","title":"随堂测","question":"1+1=?","options":["1","2","3"],"answer":1,"explanation":"基本加法"}
```

```interactive-block
{"type":"experiment","template":"ellipse-rectangle-v1"}
```

```interactive-visual
<!-- title: 参数滑块演示 | canvas: dark | height: 320 -->
<div class="viz-root">
  <svg viewBox="0 0 200 100"><circle cx="50" cy="50" r="20"></circle></svg>
  <input type="range" id="r" min="1" max="10" value="5" />
</div>
<script>
const input = document.getElementById("r");
function render() {
  window.ProfessorViz.reportState({"summary": "半径 5", "params": {"r": 5}, "metrics": {"area": 78.5}});
}
input.addEventListener("input", render);
render();
</script>
```
"""
    report = validate_markdown_content(markdown)
    assert report.ok is True
    assert report.errors == []
    assert report.warnings == []
    assert report.stats["block_count"] == 6
    assert report.stats["visual_count"] == 1
    assert report.stats["block_types"] == {
        "flow": 1,
        "bars": 1,
        "compare": 1,
        "stepper": 1,
        "quiz": 1,
        "experiment": 1,
    }


def test_track_a_errors_quiz_answer_bars_range_and_bad_json():
    markdown = r"""# 故障样本

```interactive-block
{"type":"quiz","question":"越界题","options":["A","B"],"answer":5}
```

```interactive-block
{"type":"bars","items":[{"label":"错误值","value":120}]}
```

```interactive-block
{"type":"flow","steps":[{"label":"\lambda"}]}
```

```interactive-block
{"type":"flow","steps":[{"label":"坏 JSON", "x": NaN}]}
```

```interactive-block
{"type":"experiment","template":"unknown-v9"}
```
"""
    report = validate_markdown_content(markdown)
    assert report.ok is False
    codes = {issue.code for issue in report.errors}
    assert "QUIZ_INVALID_ANSWER" in codes
    assert "BARS_VALUE_OUT_OF_RANGE" in codes
    assert "BLOCK_INVALID_JSON" in codes
    assert "EXPERIMENT_INVALID_TEMPLATE" in codes
    assert any("双写" in issue.message for issue in report.errors)
    assert any("Invalid JSON constant" in issue.message for issue in report.errors)


def test_track_a_trailing_comma_and_alias_produce_warnings_only():
    markdown = """# 容错提示

```interactive-block
{"type":"mcq","question":"选哪个","options":["甲","乙"],"answer":"B","explanation":"选乙",}
```
"""
    report = validate_markdown_content(markdown)
    assert report.ok is True
    warn_codes = {w.code for w in report.warnings}
    assert "BLOCK_TRAILING_COMMA" in warn_codes
    assert "BLOCK_TYPE_ALIAS" in warn_codes


def test_track_b_blocks_external_urls_and_unbalanced_tags_and_warns_report_state():
    markdown = """# 沙箱检测

```interactive-visual
<script src="https://cdn.example.com/lib.js"></script>
<svg viewBox="0 0 100 100"><rect width="10" height="10" />
<button id="go">运行</button>
<script>
document.getElementById("go").addEventListener("click", () => {});
</script>
```
"""
    report = validate_markdown_content(markdown)
    assert report.ok is False
    error_codes = {e.code for e in report.errors}
    warn_codes = {w.code for w in report.warnings}
    assert "VISUAL_EXTERNAL_URL" in error_codes
    assert "VISUAL_UNBALANCED_TAGS" in error_codes
    assert "VISUAL_MISSING_TITLE" in warn_codes
    assert "VISUAL_MISSING_REPORT_STATE" in warn_codes


def test_unclosed_fence_and_empty_markdown():
    empty_report = validate_markdown_content("   \n  ")
    assert empty_report.ok is False
    assert empty_report.errors[0].code == "MARKDOWN_EMPTY"

    unclosed = "# 标题\n\n```interactive-block\n{\"type\":\"flow\",\"steps\":[{\"label\":\"a\"}]}\n"
    unclosed_report = validate_markdown_content(unclosed)
    assert unclosed_report.ok is False
    assert any(e.code == "UNCLOSED_FENCE" and e.line == 3 for e in unclosed_report.errors)


def _visual_report(body):
    return validate_markdown_content(f"# 课程\n\n~~~interactive-visual\n<!-- title: 图解 -->\n{body}\n~~~")


@pytest.mark.parametrize("body", [
    '<script src=//cdn.example/app.js></script>',
    '<img src="graph.png">',
    '<a href="https://example.com">链接</a>',
    '<svg><image xlink:href="https://example.com/image.png"/></svg>',
    '<style>@font-face { src: url(https://cdn.example/file.woff) }</style>',
    '<style>@import url("//cdn.example/style.css");</style>',
    """<script>fetch('https://example.com')</script>""",
    """<script>const img = new Image(); img.src = 'https://example.com';</script>""",
    """<script type="module">import x from '/x.js';</script>""",
])
def test_external_dependencies_are_blocking_and_located_at_the_fence(body):
    report = _visual_report(body)
    assert not report.ok
    issue, = report.errors
    assert (issue.severity, issue.code, issue.line, issue.block_kind) == ("error", "VISUAL_EXTERNAL_URL", 3, "visual")


@pytest.mark.parametrize("body", [
    "<svg><g></svg></g>",
    "<div><span>读数</div>",
    "<script>render()",
    "<style>div{color:red}",
])
def test_required_tags_must_close_in_order(body):
    report = _visual_report(body)
    assert not report.ok
    assert [(e.code, e.line) for e in report.errors] == [("VISUAL_UNBALANCED_TAGS", 3)]


def test_static_examples_local_fragments_and_dynamic_readings_are_not_external_calls():
    report = _visual_report("""
<!-- <script src="https://example.com"></script> -->
<style>/* @import "theme.css"; */ .node {fill: url(#shade)}</style>
<div><p>进度<br><input type="range"><img src="data:image/png;base64,abc"></div>
<svg xmlns="http://www.w3.org/2000/svg"><use href="#bar"/></svg>
<script>
// fetch("https://example.com")
const hint = "fetch('demo')", svg = "<svg>";
function draw(frame) { window.ProfessorViz?.reportState({summary: frame.label, params: {}, metrics: frame.metrics}); }
</script>""")
    assert report.ok and not report.warnings


def test_control_without_real_call_suggests_reporting_all_three_stages():
    report = _visual_report("""
<svg></svg><script>
// window.ProfessorViz.reportState({})
const hint = "window.ProfessorViz.reportState({})";
document.addEventListener ("click", draw);
</script>""")
    assert report.ok
    issue, = report.warnings
    assert (issue.severity, issue.code, issue.line) == ("warning", "VISUAL_MISSING_REPORT_STATE", 3)
    assert all(stage in issue.message for stage in ("首次", "操作", "重置"))


@pytest.mark.parametrize("field, changes", [
    ("summary", {"summary": "长" * (LIMITS["summary"] + 1)}),
    ("fields", {"metrics": {str(i): i for i in range(LIMITS["fields"] + 1)}}),
    ("key", {"params": {"k" * (LIMITS["key"] + 1): 1}}),
    ("text", {"params": {"name": ["x" * (LIMITS["text"] + 1)]}}),
    ("array", {"metrics": {"items": [0] * (LIMITS["array"] + 1)}}),
    ("bytes", {"params": {"rows": ["汉" * LIMITS["text"]] * LIMITS["array"]}}),
])
def test_literal_limits_match_citation_contract(field, changes):
    state = {"summary": "初始", "params": {}, "metrics": {}, **changes}
    report = _visual_report(f"<script>ProfessorViz.reportState({json.dumps(state)});</script>")
    assert report.ok
    issue, = report.warnings
    assert (issue.severity, issue.code, issue.line) == ("warning", "VISUAL_STATE_LIMIT", 3)
    assert str(LIMITS[field]) in issue.message


def test_literal_js_object_and_bad_state_shape_are_checked_without_running_js():
    report = _visual_report(f"""<script>
ProfessorViz.reportState({{summary:'{'x' * (LIMITS["summary"] + 1)}', params:{{}}, metrics:{{}},}});
ProfessorViz.reportState({{summary:'值', params:{{x:{{nested:1}}}}, metrics:{{}}}});
</script>""")
    assert report.ok
    assert [w.code for w in report.warnings] == ["VISUAL_STATE_LIMIT", "VISUAL_INVALID_STATE"]


def test_shared_markdown_parse_and_legacy_fences_in_containers():
    markdown = """# 文本

> ~~~interactive
> {"type":"quiz","question":"题","options":["甲","乙"],"answer":2}
> ~~~

- ~~~interactive
  <!-- title: 图 -->
  <svg/>
  ~~~

> ~~~interactive
> {"type":"flow","steps":["甲"]}

后文""".replace("\n", "\r\n")
    report = validate_markdown_content(markdown)
    assert report == validate_markdown_content(markdown, tokens=markdown_tokens(markdown))
    assert {(e.code, e.line, e.block_kind) for e in report.errors} == {
        ("QUIZ_INVALID_ANSWER", 3, "block"), ("UNCLOSED_FENCE", 12, "block"),
    }
    assert (report.stats["block_count"], report.stats["visual_count"], report.stats["char_count"]) == (2, 1, 4)


def test_ordinary_code_html_comments_and_unreferenced_note_do_not_become_widgets():
    markdown = """# 文本

~~~~html
~~~interactive-visual
<script src="https://example.com"></script>
~~~
~~~~

<!--
~~~interactive-block
-->

[^unused]:
    ~~~interactive-block
    {bad}
    ~~~"""
    report = validate_markdown_content(markdown)
    assert report.ok and not report.warnings
    assert report.stats["block_count"] == report.stats["visual_count"] == 0
    assert report.stats["char_count"] > len("文本")
