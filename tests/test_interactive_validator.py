"""Unit tests for dual-track interactive content static validation."""
from backend.services.interactive_validator import validate_markdown_content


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
