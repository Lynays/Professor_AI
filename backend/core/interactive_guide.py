"""Hybrid dual-track interactive content protocol and Markdown filtering."""
import re

from backend.models.visual_context import ELLIPSE, LIMITS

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


_PROTOCOL = r"""
### 双轨可互动内容规范
在 Markdown 中使用独立、成对闭合的三反引号围栏，开头标明语言。旧围栏 `interactive` 兼容 JSON 对象或 HTML。

#### `interactive-block` 原生卡片
每块只放一个严格合法 JSON 对象。type 从以下选择，可加 title 和说明 caption。字段支持行内 Markdown 与 KaTeX，JSON 内反斜杠双写，如 `"$f(x)=\\frac{1}{x}$"`。下列 [] 表示非空数组，? 标注可选字段。
- flow 流程：steps[{label, detail?, badge?}]。
- bars 重点：items[{label, level?, value?, description?, detail?}]。默认用 level，若用 0–100 的 value，caption 须说明数值含义及教材表、测验或计算规则，自拟数据注明示例。
- compare 对照：tabs[{label, summary?, points[字符串], example?}]，或分组 groups[{title, subtitle?, items[{label, detail?}], shared?, sharedDetail?}]。
- stepper 推导：steps[{title, content, highlight?}]。
- quiz 自测：question、options（至少两个非空字符串）、answer（从 0 开始的整数选项索引）、explanation 解析。
- experiment 固定实验：template 仅支持 `%s`（椭圆半轴 4 和 2）。

#### `interactive-visual` 动态图解
曲线、几何、模拟、算法动画等使用自包含 HTML/SVG/JS。首行可写 `<!-- title: 图解标题 | canvas: dark -->`。控件、内联样式、响应式 SVG（viewBox 留足边距）、脚本和首次绘制放在同一围栏内。禁止外部依赖、外链资源及网络请求。普通 html 或 javascript 围栏只显示源码。
可操作图必须在首次绘制、每次操作和重置绘制完成后调用 `window.ProfessorViz.reportState({summary, params, metrics})`。摘要、参数与读数须对应当前画面。
""" % ELLIPSE


def _state_limits() -> str:
    return (
        f"summary 为非空摘要，最多 {LIMITS['summary']} 字符。params、metrics 各为最多 {LIMITS['fields']} 项的对象，"
        f"键长 1–{LIMITS['key']} 字符。值为有限数字、布尔值、至多 {LIMITS['text']} 字符的文本，"
        f"或最多 {LIMITS['array']} 项的上述标量数组。整帧不超过 {LIMITS['bytes']} UTF-8 字节。\n"
    )


_COMPONENT_DETAILS = {
    "flow": ("流程图", "每步 label 简述变化，badge 可标阶段，点击后用 detail 解释原因。"),
    "bars": ("权重图|进度条", "level 可用“核心重点”“重要”等等级，description 概括依据，detail 补充解释。"),
    "compare": ("对比卡|结构图", "tabs 按相同维度列出 points。groups 用 shared 标注共享部分，sharedDetail 解释共享范围。"),
    "stepper": ("分步推导|逐步推导", "每步用 title 点明目标，highlight 展示关键式，content 解释上一步如何得到这一步。"),
    "quiz": ("自测|测验", "先核对选项，再填 answer。若第二项正确，answer 写数字 1，explanation 解释判断依据。"),
    "experiment": ("原生实验", "原生模板仅需 type 和 template。半宽 x、半高 y 对应的矩形面积为 4xy。"),
    "visual": ("滑块|动画|动态图|交互图",
        "可用 .viz-root、.viz-stage、.viz-controls、.viz-metrics、.viz-actions 和 var(--viz-ink)、"
        "var(--viz-accent)。让首次加载、操作和重置共用绘制函数，同步更新高亮、控件、读数及上报。"
    ),
}

_SORT = """
冒泡排序用 HTML 动画演示各轮相邻比较及交换前后。按教材生成步骤，位置从 1 开始。自拟升序示例：
```interactive-visual
<!-- title: 冒泡排序 -->
<div id="values"></div><p id="label"></p>
<button id="prev">上一步</button><button id="next">下一步</button><button id="reset">重置</button>
<script>
const $ = id => document.getElementById(id);
const frames = [
  [[4,2,5], [1,2], "交换前，比较 4 和 2"],
  [[2,4,5], [1,2], "交换后，2 在 4 前面"],
  [[2,4,5], [2,3], "比较 4 和 5，无需交换"],
  [[2,4,5], [1,2], "第二轮比较 2 和 4，无需交换，排序完成"]
];
let i = 0;
function draw(index) {
  i = index;
  const [array, positions, label] = frames[i];
  const step = i + 1;
  const summary = "第 " + step + " 步：" + label;
  $("values").innerHTML = array.map((v,j) => positions.includes(j+1) ? "<mark>"+v+"</mark>" : v).join(", ");
  $("label").textContent = summary;
  $("prev").disabled = i === 0;
  $("next").disabled = i === frames.length - 1;
  window.ProfessorViz.reportState({summary, params:{array, positions, order:"ascending"}, metrics:{step}});
}
$("prev").onclick = () => draw(i-1);
$("next").onclick = () => draw(i+1);
$("reset").onclick = () => draw(0);
draw(0);
</script>
```
"""

# Only these authored examples can be emitted. Never interpolate a topic or a draft.
_EXAMPLES = (
    (r"冒泡排序|bubble[ -]?sort", "visual", _SORT),
    (r"椭圆|ellipse", "experiment", f"""
椭圆内接矩形：仅在半轴为 4 和 2 时使用，先问“矩形越来越宽，面积一定越来越大吗？”，再试两端并解释转折。
```interactive-block
{{"type":"experiment","template":"{ELLIPSE}"}}
```
"""),
    (r"浏览器访问|网页访问|访问网页|dns 解析", "flow", """
```interactive-block
{"type":"flow","title":"浏览器访问网页","steps":[{"label":"解析 URL","detail":"提取主机名。"},{"label":"查询地址","detail":"检查缓存，必要时进行 DNS 查询。"}]}
```
"""),
    (r"拉格朗日乘数|lagrange multiplier", "bars", r"""
```interactive-block
{"type":"bars","items":[{"label":"拉格朗日乘数法","level":"核心重点","description":"等式约束下构造 $F=f-\\lambda g$。"}]}
```
"""),
    (r"进程.{0,6}线程|线程.{0,6}进程", "compare", """
```interactive-block
{"type":"compare","title":"进程与线程","groups":[{"title":"进程 A","items":[{"label":"线程 1"},{"label":"线程 2"}],"shared":"进程地址空间","sharedDetail":"线程共享堆，各有自己的调用栈。"}]}
```
"""),
    (r"inner join|left join|内连接|左连接", "compare", """
```interactive-block
{"type":"compare","tabs":[{"label":"INNER JOIN","points":["只输出满足连接条件的行对。"]},{"label":"LEFT JOIN","points":["保留左表未匹配的行，右侧列补 NULL。"]}]}
```
"""),
)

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


def interactive_instructions(skill_name: str, *, topic: str = "", feedback: str = "") -> str:
    """MCP and unscoped callers get the complete field reference without topical examples."""
    rules = {"write-lecture": _LECTURE_RULES, "answer-question": _QA_RULES}.get(skill_name)
    if not rules:
        return ""
    guide = _PROTOCOL + _state_limits() + rules
    # Feedback already contains the diagnostic and location in the supplied context.
    # Use the stable error prefix to select a hint, without duplicating that text.
    selected = {kind for kind, (cue, _) in _COMPONENT_DETAILS.items()
                if re.search(rf"(?<![a-z]){kind}(?![a-z])|{cue}", topic, re.I)
                or kind.upper() + "_" in feedback}
    examples = []
    for pattern, kind, example in _EXAMPLES:
        if re.search(pattern, topic, re.I):
            selected.add(kind)
            examples.append(example)
    if selected:
        guide += "\n#### 本次组件字段提示\n"
        guide += "".join(f"- {kind}：{hint}\n" for kind, (_, hint) in _COMPONENT_DETAILS.items() if kind in selected)
    if examples:
        guide += "\n#### 专题示例（仅供选用，以本次要求与教材为准）\n" + "".join(examples)
    return guide
