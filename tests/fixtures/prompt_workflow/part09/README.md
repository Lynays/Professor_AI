# Part 09 互动指导与校验

基线为 `47fcd85d601ad9304f7e905849e2ead56b56330c`，树为 `f0c80dfb63f338f6e79ea9dfe62f1790e7235577`。分支为 `codex/prompt-workflow-09-b66f`。本地离线回放，独立审查待签。

## 消息与协议清单

[冒泡排序命中样本](matched.json) 与 [史料考证未命中样本](unmatched.json) 来自 [两入口回放](../../../test_interactive_delivery.py) 的自定义写作。取自 Gemini 兼容 SDK 交给 httpx.MockTransport 的 messages，只有合成需求、合成大纲及空画像。命中时追加 visual 字段说明和一段含上一步、下一步、重置的完整动画。未命中时保留通用协议和原有使用原则。两条路径均只写一次。

| 指导范围 | Python 字符数 |
| --- | ---: |
| 基线讲义 | 4,132 |
| 通用讲义 | 1,562 |
| 通用问答 | 1,397 |
| 冒泡排序讲义 | 2,835 |
| 椭圆内接矩形讲义 | 1,803 |
| LEFT JOIN 讲义 | 1,839 |

六次只使用通用指导为 9,372 字符，基线为 24,792。未测真实模型的生成合法率、token 开销或费用。按当前单元标题和主题、自定义需求摘要主题（缺失时取原需求）或当前问题匹配。前文、同批候选、教材全文和历史问答不用于专题匹配。修复消息以错误代码选择组件提示，定位和原稿继续只放在既有上下文。MCP 的规范读取保留通用字段。规划、终审、练习和评分均不注入指导。讲义和问答原有使用原则、数量与强制程度不变。

| 轨道 | 约定 |
| --- | --- |
| interactive-block | 一个合法 JSON 对象，公式反斜杠双写。flow 用 steps，bars 用 items，数值在 caption 说明含义、来源或示例。compare 用 groups 或 tabs，stepper 用 steps，quiz 用 question、options、从 0 起算的整数 answer 和 explanation，experiment 用 ellipse-rectangle-v1 |
| interactive-visual | 自包含 HTML、SVG、JS，禁用外部依赖。可操作图初绘、操作和重置后同步上报 summary、params、metrics，引用模型与指导共读 [共享限额](../../../../shared/visual-state-limits.json) |
| 兼容与计数 | 保留 interactive 旧围栏，按 JSON 对象或 HTML 分轨。复用 Markdown 源位置、GFM 脚注和可见性规则，互动不计入正文和术语首现。普通代码保留原有口径 |

## 两入口对照

网页在单元候选进入已有规则修复前校验。修复提示使用单元号、单元内围栏起始行、代码和说明。修完仍有明确错误时，满分终审也保留“有待修订”。终审异常优先保留“终审未完成”。状态或说明建议不占用重试。自定义课没有单元循环，显示首个错误或互动建议，不把无标题建议变成模板要求。

网页提交前再校验最终整篇。正文有互动或诊断时，SSE 结果的 `interactive_validation` 与 MCP `validate_lecture_markdown` 逐字段相同，含严重度、代码、整篇围栏起始行、类别、消息及统计。普通课无诊断时沿用原 SSE 字段。任务和课程详情保留 `review_warning`，不新增数据库列。MCP 草稿继续分开报告模板得分与互动合法性，未调整工具调用顺序和定稿逻辑。

| 自定义测试正文 | 两端相同的诊断 | 差异 |
| --- | --- | --- |
| 旧围栏测验与内联 SVG | 无 | 无 |
| 坏 JSON、答案越界、外链、错标签、未闭合 | error，分别为 BLOCK_INVALID_JSON 第 3 行、QUIZ_INVALID_ANSWER 第 7 行、VISUAL_EXTERNAL_URL 第 11 行、VISUAL_UNBALANCED_TAGS 第 16 行、UNCLOSED_FENCE 第 21 行 | 无 |
| 控件缺状态、字面量超限 | warning，VISUAL_MISSING_REPORT_STATE 第 3 行、VISUAL_STATE_LIMIT 第 8 行 | 无 |
| 普通 Markdown 代码内嵌围栏文本 | 互动数为零，仅 MARKDOWN_NO_HEADING 建议 | 无 |

六单元回放中，第二单元测验越界只重试该单元，首稿六次、规则修复一次、终审一次。SQLite 恢复已扣额度的任务，从第三单元继续。只有建议时写六次、终审一次。另在临时回放中核对业务提交后、SSE 提交前的恢复和修订引入坏互动的候选选择，均通过。

## 浏览器读数

独立无头 Edge、隔离 Vite 与模拟 API。原 [interactive.spec.ts](../../../../frontend/e2e/interactive.spec.ts) 13 项通过，覆盖两类脚注、放大往返、聚焦问答、历史、PDF 分屏、390px 窄屏和无互动课程。补充 7 组三态回放通过。同步核对 DOM 或 SVG、引用请求和刷新后的历史，另将 21 个实际请求中的 visual_context 送入后端引用模型与 normalized_context，所有重置值均回到初始值。

| 样本 | 初始 | 操作后 | 重置后 |
| --- | --- | --- | --- |
| 讲义排序、答复排序、指导原文 | [4,2,5]，第 1 步 | [2,4,5]，第 2 步 | [4,2,5]，第 1 步 |
| 旧课脚注图 | [4,2,5] | [9,3,7]，比较 9 和 3 | [4,2,5] |
| 新旧椭圆，依次为半宽、半高、面积 | 3.500、0.968、13.555 | 2.830、1.413、16.000 | 3.500、0.968、13.555 |
| 定位最大面积 | 3.500、0.968、13.555 | 2.828、1.414、16.000 | 3.500、0.968、13.555 |

滑块 2.83 的实际面积为 15.999990098746938。定位最大值使用 maximum，服务端复算面积为 16。静态检查只识别可定位的资源、标签、调用和字面量，无法证明任意动态 JS 每帧上报正确。未修改沙箱、引用验收、前端或助教专用指令。

## 复跑

沿用 [Part 08 隔离入口和 Windows 连接释放步骤](../part08/README.md#离线验证)，用 Python 3.13.13、MODEL_PROVIDER=ollama、MODEL_NAME=offline-test、OLLAMA_BASE_URL=http://ollama.test。基线使用指定 Git 提交的 archive，候选使用当前工作树。两端分别运行 replay.py，隔离 SQLite、教材、日志和讲义目录。完整请求通过 FastAPI TestClient、SSE、CrewAI 与 SDK，模型响应由 MockTransport 或测试替身提供。

- 互动与写作专项使用 test_interactive_content、test_interactive_guide_layers、test_interactive_validator、test_interactive_delivery、test_writing_delivery 和入口自带的消息契约。
- Part 07 四类 P1 按 test_outline_mapping 的 revision_identity、local_operations、move_keeps、custom_concept 过滤。
- 前端在 frontend 下执行 `npm.cmd test -- --maxWorkers=2`。浏览器三态补充脚本、画面和请求留在本地测试产物，未写入产品代码。

| 验收范围 | 通过 | 失败 |
| --- | ---: | ---: |
| Part 08 基线全量 | 708 | 4 |
| Part 09 候选全量 | 749 | 4 |
| 互动、写作与消息契约专项 | 95 | 0 |
| Part 07 四类 P1 | 87 | 0 |
| 前端 Vitest | 126 | 0 |
| Playwright 既有用例与补充回放 | 13 + 7 | 0 |

全量无跳过，新增 41 项均通过。专项与全量有重叠。三个历史 Markdown 原始字节断言均在 checker/backstory.md 遇到 CRLF 差异。三份清单中受保护的 45、27、42 项已分别用 Git 原文和内存中统一为 LF 的内容核对，均匹配。另一项为 Windows 上任务日志模式读到 0666，断言要求 0600。未改清单或权限断言，未验证 Windows ACL。

开发中先做了未配置模型名的试跑，基线多出一例 Agent 构造失败。候选初跑读到尚未完成的图解校验代码，另暴露普通课 SSE 多出字段和 MCP 模板评分混入互动错误。修正后使用上述相同离线配置从头复跑，两边仅余同四项环境失败。
