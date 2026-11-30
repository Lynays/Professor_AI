"""Hybrid dual-track interactive content protocol and Markdown filtering."""

INTERACTIVE_FENCES = frozenset({"interactive-block", "interactive-visual", "interactive"})


def _parse_fence_open(line: str):
    stripped = line.lstrip(" ")
    if len(line) - len(stripped) > 3:
        return None
    if not stripped or stripped[0] not in ("`", "~"):
        return None
    char = stripped[0]
    count = 0
    while count < len(stripped) and stripped[count] == char:
        count += 1
    if count < 3:
        return None
    info = stripped[count:].strip()
    if char == "`" and "`" in info:
        return None
    lang = info.split()[0].lower() if info else ""
    return char, count, lang


def _is_fence_close(line: str, char: str, min_count: int) -> bool:
    stripped = line.lstrip(" ")
    if len(line) - len(stripped) > 3:
        return False
    if not stripped or stripped[0] != char:
        return False
    count = 0
    while count < len(stripped) and stripped[count] == char:
        count += 1
    return count >= min_count and not stripped[count:].strip()


def strip_interactive_blocks(markdown: str) -> str:
    """Remove interactive fenced blocks while preserving prose and regular code blocks."""
    if not markdown:
        return ""
    output = []
    active_fence = None  # (char, count, is_interactive)
    for line in markdown.splitlines(keepends=True):
        if active_fence is not None:
            char, count, is_interactive = active_fence
            if _is_fence_close(line, char, count):
                active_fence = None
                if not is_interactive:
                    output.append(line)
            elif not is_interactive:
                output.append(line)
            continue

        opened = _parse_fence_open(line)
        if opened is not None:
            char, count, lang = opened
            is_interactive = lang in INTERACTIVE_FENCES
            active_fence = (char, count, is_interactive)
            if not is_interactive:
                output.append(line)
        else:
            output.append(line)
    return "".join(output)


_COMMON_SCHEMA = r"""
### 双轨可互动内容规范（Hybrid Interactive Blocks）

为了让讲义与答疑真正图文并茂、便于动手探索，你可以在合适的位置插入以下两种围栏代码块（前端会自动将其渲染为可交互卡片；其余正文仍按正常 Markdown 与 KaTeX 编写）：

#### 轨道 A：`interactive-block`（原生可互动文本与结构图，严格合法 JSON，适合高频使用）
支持 5 种 `type`，字段中支持行内 Markdown 与 KaTeX（注意 JSON 中反斜杠需双写，如 `"$f(x)=\\frac{1}{x}$"`）：

1. **`flow`（流程图 / 链路步骤图，点击可看每步详情，支持逐步高亮）**：
```interactive-block
{"type":"flow","title":"浏览器访问网页的完整链路","caption":"点击任意步骤查看原理解析","steps":[{"label":"用户输入 URL","detail":"解析协议、域名、端口与路径。"},{"label":"DNS 解析域名，获取 IP 地址","detail":"通过本地缓存与递归查询定位目标服务器。"},{"label":"建立网络连接（TCP + TLS 或 QUIC）","detail":"完成握手与加密通道协商。"}]}
```

2. **`bars`（知识点权重 / 重点程度 / 对比进度条）**：
```interactive-block
{"type":"bars","title":"本节核心知识点权重","items":[{"label":"拉格朗日乘数法","level":"核心重点","value":100,"description":"构造 $F=f-\\lambda g$，求偏导并判断极值。","detail":"等式约束下目标梯度与约束梯度共线。"},{"label":"三分法","level":"重要","value":78,"description":"理解一维单谷函数的搜索区间更新规则。"}]}
```

3. **`compare`（结构分组架构图 或 概念对比切换卡）**：
   - 分组结构图（如进程/线程与共享资源、层次架构）：使用 `groups` 数组，每组含 `title`、`subtitle`（可选）、`items`（每项 `{label, detail?}`）、`shared`（可选，底部共享资源框）与 `sharedDetail`（可选）：
```interactive-block
{"type":"compare","title":"进程与线程结构对比","caption":"点击模块查看隔离与共享关系","groups":[{"title":"进程 A","items":[{"label":"线程 1","detail":"拥有独立调用栈与寄存器"},{"label":"线程 2"},{"label":"线程 3"}],"shared":"进程内共享资源","sharedDetail":"共享代码段、堆内存与打开的文件句柄"},{"title":"进程 B","items":[{"label":"线程 1"},{"label":"线程 2"},{"label":"线程 3"}],"shared":"进程内共享资源"}]}
```
   - 易混概念对比（如 `INNER JOIN` vs `LEFT JOIN`、同步 vs 异步）：使用 `tabs` 数组，每项含 `label`、`summary`、`points`（字符串数组）、`example`（可选）。

4. **`stepper`（分步推导 / 算法演进步进器，支持上一步/下一步）**：
   - `{"type":"stepper","title":"逐步推导","steps":[{"title":"步骤标题","highlight":"核心公式或关键变化","content":"为什么这样做以及推理过程"}]}`

5. **`quiz`（随堂微自测，点选即时反馈解析）**：
   - `{"type":"quiz","title":"随堂检验","question":"题干","options":["选项A","选项B","选项C"],"answer":1,"explanation":"解析"}`

#### 轨道 B：`interactive-visual`（沙箱交互式图解实验台，自包含 HTML + SVG + JS）
适合**函数曲线、几何动态关系、物理/化学模拟、算法/数据结构演示、可调参数实验**。
- 首行可写 `<!-- title: 标题 | canvas: dark -->`（数学坐标/几何图推荐 `canvas: dark` 高对比度风格，也可省略使用主题默认画布）。
- 必须完全自包含：严禁引用外部 CDN/图片/字体；使用内联 `<svg viewBox="...">`（留足边距防止文字裁切）和原生 `<script>`。
- 沙箱已内置主题变量与基础样式类，直接使用即可获得统一视觉效果：
  - CSS 变量：`var(--viz-ink)`、`var(--viz-muted)`、`var(--viz-accent)`、`var(--viz-accent-soft)`、`var(--viz-axis)`、`var(--viz-line)`、`var(--viz-surface)`
  - 样式类：`.viz-root`（外容器）、`.viz-stage`（SVG 画布区）、`.viz-controls`（滑块区，直接放 `<input type="range">`）、`.viz-metrics` + `.viz-metric` + `.viz-metric-label` + `.viz-metric-value`（大号实时数值读数）、`.viz-actions` + `.viz-btn`（如「调整至最大面积」「重置视角」预设按钮）、`.viz-caption`（底部说明文字）。
- 示例（椭圆内接矩形面积交互实验）：
```interactive-visual
<!-- title: 椭圆内接最大矩形面积演示 | canvas: dark -->
<div class="viz-root">
  <div class="viz-stage">
    <svg viewBox="0 0 420 220" width="100%" aria-label="椭圆内接矩形">
      <line x1="30" y1="110" x2="390" y2="110" stroke="var(--viz-axis)" stroke-width="1.2"/>
      <line x1="210" y1="16" x2="210" y2="204" stroke="var(--viz-axis)" stroke-width="1.2"/>
      <ellipse cx="210" cy="110" rx="144" ry="72" fill="none" stroke="var(--viz-ink)" stroke-width="2"/>
      <rect id="box" x="100" y="70" width="220" height="80" fill="var(--viz-accent-soft)" stroke="var(--viz-accent)" stroke-width="2"/>
      <circle id="pt" cx="320" cy="70" r="5.5" fill="var(--viz-accent)"/>
      <text id="ptLabel" x="328" y="62" fill="var(--viz-accent)" font-size="13">(x, y)</text>
    </svg>
  </div>
  <div class="viz-controls">
    <input id="slider" type="range" min="0.2" max="3.95" step="0.01" value="3.50" aria-label="调整 x 坐标"/>
  </div>
  <div class="viz-metrics">
    <div class="viz-metric"><span class="viz-metric-label">x 坐标</span><strong id="mx" class="viz-metric-value">3.500</strong></div>
    <div class="viz-metric"><span class="viz-metric-label">y 坐标</span><strong id="my" class="viz-metric-value">0.968</strong></div>
    <div class="viz-metric"><span class="viz-metric-label">矩形面积 4xy</span><strong id="ma" class="viz-metric-value">13.555</strong></div>
  </div>
  <div class="viz-actions"><button id="optBtn" class="viz-btn" type="button">调整至最大面积</button></div>
</div>
<script>
const s = document.getElementById('slider'), box = document.getElementById('box'), pt = document.getElementById('pt'), lbl = document.getElementById('ptLabel');
const mx = document.getElementById('mx'), my = document.getElementById('my'), ma = document.getElementById('ma');
function render(x) {
  const y = 2 * Math.sqrt(Math.max(0, 1 - (x * x) / 16));
  const px = x * 36, py = y * 36;
  box.setAttribute('x', (210 - px).toFixed(1)); box.setAttribute('y', (110 - py).toFixed(1));
  box.setAttribute('width', (2 * px).toFixed(1)); box.setAttribute('height', (2 * py).toFixed(1));
  pt.setAttribute('cx', (210 + px).toFixed(1)); pt.setAttribute('cy', (110 - py).toFixed(1));
  lbl.setAttribute('x', (218 + px).toFixed(1)); lbl.setAttribute('y', (102 - py).toFixed(1));
  mx.textContent = x.toFixed(3); my.textContent = y.toFixed(3); ma.textContent = (4 * x * y).toFixed(3);
}
s.addEventListener('input', () => render(parseFloat(s.value)));
document.getElementById('optBtn').addEventListener('click', () => { const opt = 2 * Math.SQRT2; s.value = opt.toFixed(2); render(opt); });
render(parseFloat(s.value));
</script>
```
"""

_LECTURE_RULES = """
#### 授课讲义使用原则
- **服务理解而非堆砌**：每个教学单元按需嵌入 1～3 个高价值交互块（核心直觉、数学/算法/架构图解用 `interactive-visual` 或 `compare`/`flow`，推导过程用 `stepper`，单元总结或易混点用 `bars`/`quiz`）。
- **学科自适应**：数理/工程/计算机类课程积极使用带滑块与实时读数的 `interactive-visual` 和结构/流程图；人文/历史/理论类课程优先使用 `flow`（脉络）、`bars`（重点权重）、`compare`（观点/概念对照）与 `quiz`，不生硬塞入无关滑块。
- **不计入字数预算**：交互代码块不会计入正文字符数或触发英文术语首现检查，请确保正文讲解本身依然完整、循序渐进，且不得在图解中伪造课件原文数据。
"""

_QA_RULES = """
#### 助教问答使用原则
- 仅当学生的问题涉及**流程链路、概念区分、结构关系、函数/几何直观或分步推导**时，附带 1 个精炼的 `interactive-block` 或紧凑型 `interactive-visual`（注意问答栏较窄，SVG 请使用响应式 `viewBox` 且文字清晰不拥挤）。
- 对于简单事实确认或一句话能答清的问题，直接用清晰简洁的 Markdown 回答，不要强行插入交互块。
"""


def interactive_instructions(skill_name: str) -> str:
    """Return interactive block guidance for lecture writing or Q&A skills."""
    if skill_name == "write-lecture":
        return _COMMON_SCHEMA + _LECTURE_RULES
    if skill_name == "answer-question":
        return _COMMON_SCHEMA + _QA_RULES
    return ""
