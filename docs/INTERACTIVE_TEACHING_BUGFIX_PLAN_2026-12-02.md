# 交互图文修复文档

2026 年 12 月 2 日审查确认了五个可复现的问题，五项修复的实测结果见文末验收记录。优先处理的是旧讲义串章和断线重试。前者会让助教拿着错误章节作答，后者会为学生的一次提问生成两条记录。交互图文的产品行为见[原施工文档](INTERACTIVE_TEACHING_PLAN_2026-12-02.md)。

| 顺序 | 优先级 | 学生应看到的结果 |
|---|---|---|
| 1 | P2 | 在旧讲义里引用一张图，助教收到图所在章节的课文。 |
| 2 | P2 | 发送后断线，重试能取回原回答，历史里只有一轮问答。 |
| 3 | P2 | 重新打开课程，可以展开历史引用，看到当时的数组或实验读数。 |
| 4 | P2 | 能正常显示的椭圆模板，也能点击「解释当前结果」。 |
| 5 | P3 | 脚注中的图上报读数后，可以从原处带图提问。 |

## 1. 对齐旧讲义的图与章节

**复现。** 用旧版章节切分逻辑保存下列讲义，再用当前接口读取。旧库把公式中的独立等号识别为 Markdown 标题下划线，多存了一条章节记录。「数值实验」在旧库中排第 3，新解析器将它识别为第 2 个标题。图块清单按序号取了旧库第 2 条。实测追问返回 HTTP 200，传给助教的课文只有公式片段，缺少「此处讲解目标图」。

````markdown
# 第一节

$$
A
=
4xy
$$

# 数值实验

此处讲解目标图。

```interactive-block
{"type":"experiment","template":"ellipse-rectangle-v1"}
```
````

**修复。** 后端建立从原文标题起始行到已存章节 ID 的映射。先用现行切分结果核对库中章节的层级、标题和正文边界。遇到旧数据时，用旧规则重建原文位置，将能唯一对齐的现行标题关联到原有 ID。重名标题通过原文位置和上下文区分。无法确认归属的图下发 `section_id: null`，输入框显示「全课问答」。课程详情和提交引用共用这份映射，前端点击正文标题也按该映射选章。[图块清单](../backend/services/visual_blocks.py) · [引用核验与课文选择](../backend/services/chat_service.py) · [正文标题绑定](../frontend/src/components/markdown/MarkdownViewer.tsx)

**验收。** 从旧格式章节记录启动测试，读课程、点图、发送，断言图块的 `section_id` 等于旧库中「数值实验」的主键，模型替身收到的 `section_title` 是「数值实验」，`lecture_content` 含目标讲解。再覆盖重名小节、首个标题前的图和确实无法对齐的旧记录。客户端主动提交错误章节仍应收到 409。

## 2. 让同一次发送可以安全重试

**复现。** 发送一条带椭圆快照的问题，让服务端完成模型调用并提交事务，在客户端丢弃成功响应。用原请求体再发一次。审查时模型替身被调用 2 次，课程历史出现了两个不同的 `chat_id`。已有浏览器用例模拟第一次直接返回 503，覆盖的是服务端尚未保存的情形。

**修复。** 给 `POST /api/chat` 增加可选 `request_id`。首次发送时由客户端生成 ID，并一起保存这次发送的问题、章节和引用快照。原样重试复用整份请求。编辑问题、换图或主动再问一次时生成新 ID。ID 生成需覆盖教室局域网的普通 HTTP 环境。[请求模型](../backend/models/request_models.py) · [前端发送逻辑](../frontend/src/services/chatService.ts) · [输入框重试](../frontend/src/components/chat/ChatInput.tsx)

| 服务端收到的请求 | 处理方式 |
|---|---|
| 新 ID | 校验课程与引用，用短事务登记 `(lecture_id, request_id)`、请求内容摘要和处理状态。登记成功的请求负责调用模型，调用期间释放数据库写锁。 |
| 同 ID、同内容，仍在处理中 | 返回可识别的处理中状态，客户端等候并复用同一 ID。 |
| 同 ID、同内容，已经完成 | 核对课程访问权，返回原 `chat_id`、回答和快照。前端按 `chat_id` 合并已显示的问答。 |
| 同 ID、不同内容 | 返回带独立错误码的冲突，前端提示重新发送，避免误显示「刷新课程图解」。 |
| 旧客户端省略 ID | 沿用已有问答接口。 |

在 SQLite 中给课程和请求 ID 增加联合唯一约束。把问答记录和请求完成状态放进同一事务，学习档案更新只由首次成功写入触发。模型明确失败时释放本次处理资格并允许重试。若进程在模型返回后、结果落库前中断，用有期限的处理占用和事务内的所有者校验恢复，保证最终只写一轮历史。这个窗口的模型调用次数取决于供应方是否支持幂等。数据库沿用现有迁移机制，接在实施分支的最新编号之后。[问答事务](../backend/services/chat_service.py) · [问答路由](../backend/api/chat.py) · [迁移执行器](../backend/database/migration_runner.py)

**验收。** 用真实测试库和带计数的模型替身分别模拟「提交后丢响应」与「同 ID 并发到达」。两种情况下模型调用 1 次，历史 1 条，客户端最终拿到相同的 `chat_id`。同一句话以新 ID 主动再问应生成第 2 条。另测同 ID 换快照、模型失败后重试、旧客户端以及从现有数据库升级。

## 3. 让学生能回看引用时的具体读数

**复现。** 同一张排序图先后上报数组 `[4, 2, 5]` 和 `[9, 3, 7]`，两帧的摘要都写「升序，第一次比较，交换前」。分别引用并提问，刷新课程。数据库保存了两个数组，历史气泡却显示两条完全相同的摘要。新回答追加和历史恢复两条路径都只把 `summary` 写入前端消息。

**修复。** 两条路径共用一段消息转换逻辑，在用户消息中保留服务端返回的完整快照。引用卡默认显示摘要，提供「查看当时读数」展开项。通用图展示当时的 `state.params`、`state.metrics` 和「图界面上报」。模板图展示当时的手动或最优点操作、服务端复算值及「模板已复算」。只存摘要的旧数据仍可读，无引用的消息按普通问答展示。供模型使用的多轮历史继续使用有界摘要。[即时问答](../frontend/src/services/chatService.ts) · [历史恢复](../frontend/src/services/lectureService.ts) · [消息模型](../frontend/src/store/chatStore.ts) · [气泡展示](../frontend/src/components/chat/ChatBubble.tsx)

**验收。** 对两条同摘要问答，发送成功后和刷新课程后分别展开，看到各自的原数组与比较位置。继续操作当前图，两条历史读数保持各自的值。椭圆再测一次手动 `2.83` 与一次「定位最大面积」，即使两次面积都显示 `16.000`，也能从引用详情辨别操作。

## 4. 统一椭圆模板的识别规则

**复现。** 将下表内容分别放入 `interactive-block` 围栏。前端会清理类型名和部分 JSON 格式偏差，后端用严格 JSON 解析并精确匹配类型字符串。后两种写法能画图、能拖动，后端清单的 `template` 却为空，按钮一直显示「刷新课程以定位此图」。

| 围栏内容 | 修复后两端共同识别的模板 |
|---|---|
| `{"type":"experiment","template":"ellipse-rectangle-v1"}` | `ellipse-rectangle-v1` |
| `{"type":"Experiment","template":"ellipse-rectangle-v1"}` | `ellipse-rectangle-v1` |
| `{"type":"experiment","template":"ellipse-rectangle-v1",}` | `ellipse-rectangle-v1` |

**修复。** 将前端已经接受的写法纳入共用样例。先按标准 JSON 解析，失败时按约定修复尾逗号，保留字符串内部标点。对 `type` 去首尾空白并统一大小写，对模板名继续核对已注册的完整标识。解析结果用于认模板，围栏的原始内容仍用于生成已有的 `block_id`。未知模板或无法解析的内容显示对应原因。[前端解析](../frontend/src/components/interactive/types.ts) · [后端识别](../backend/services/visual_blocks.py) · [模板卡片入口](../frontend/src/components/interactive/InteractiveBlock.tsx)

**验收。** 表中三例分别走讲义与助手回复两种来源。检查清单中的模板名、按钮可点击、发出的 `kind` 为 `template`，后端返回对应的复算值。加入未知模板和损坏 JSON 作为反例，前后端须对能否引用给出一致结果。

## 5. 支持脚注里的交互图

**复现。** 以下脚注图在前端有可见图卡。后端目前没有识别出脚注中的围栏，图块清单为空。即使脚本成功上报这一帧，刷新后仍无法引用。

````markdown
# 排序
比较过程见图[^demo]。

[^demo]: 第一次比较

    ~~~interactive-visual
    <p>当前比较 4 和 2。</p>
    <script>window.ProfessorViz.reportState({summary:"交换前",params:{pair:[4,2]},metrics:{step:1}})</script>
    ~~~
````

**修复。** 后端解析前端支持的 GFM 脚注定义，保留围栏在原文中的起止行。讲义脚注图按定义所在位置归章，助手回复中的图沿用该回复的章节。清单生成、发送校验、历史提示词里的围栏剥离共用同一套识别结果。脚注可能被渲染器移到文末，匹配时使用原文位置。为新增识别的脚注图分配标识时，保留同一文档中既有正文图的标识。[后端 Markdown 解析](../backend/services/visual_blocks.py) · [前端围栏匹配](../frontend/src/components/interactive/InteractiveFence.tsx) · [两端共用的 Markdown 样例](../tests/fixtures/visual-markdown.json)

**验收。** 将上例同时送入前后端，清单须含一个 `visual` 图块，其行范围与前端语法树一致。从脚注图点击「解释当前结果」，断言问答收到 `pair: [4, 2]` 和 `step: 1`。另用两个章节引用同一脚注，确认只生成一个图块，且归属定义所在章节。脚注前后各放一张正文图，验证原有引用仍能提交。

## 回归与交付

审查时仓库已有的 190 个后端测试、91 个前端测试和 8 个 Chromium 用例全部通过，前端构建与 lint 通过。上述五项通过额外样例复现。实施时先把复现样例纳入仓库，记录修复前的失败断言，再以相同输入复验。

| 测试入口 | 本次应补的断言 |
|---|---|
| 后端接口与迁移 | 真实旧格式章节、模型收到的课文、丢响应与并发的调用次数、数据库唯一约束及历史回放。[后端测试](../tests/test_visual_context.py) |
| 前后端解析与组件 | 相同模板样例、脚注的源行范围、同摘要不同读数的两条消息。[前端测试](../frontend/src/test/visualReference.test.tsx) |
| Chromium | 从旧讲义与脚注发起追问、刷新后展开历史读数。用真实后端生成的图块清单或经后端测试核对的固定响应，避免现有仅识别顶层围栏的浏览器测试替身掩盖解析差异。[浏览器测试](../frontend/e2e/interactive.spec.ts) |

在项目后端环境中运行 `python -m pytest -q`。在 `frontend/` 下依次运行 `npm test`、`npm run lint`、`npm run build` 和 `npm run test:e2e`。验收记录附上错章样例实际传给助教的课文、重试得到的 `chat_id` 与调用次数，以及两条历史引用各自展开后的读数。

## 修复验收记录 · 2026 年 12 月 2 日

**修复前。** 在旧格式课程样例上，章节与图块清单断言失败，脚注图缺失。相同请求首发和重试生成了 `chat_id=1` 和 `chat_id=2`。三项模板变体的清单缺少模板标识。同摘要的两条气泡都找不到「查看当时读数」。[旧格式讲义与后端清单](../tests/fixtures/legacy-visual-course.json) · [共用模板样例](../tests/fixtures/experiment-grammar.json)

**章节与脚注。** 在临时 SQLite 库中装入旧格式章节记录，读取真实课程接口，再通过问答接口引用原文第 21 至 24 行的脚注图。章节主键为 13，模型替身收到的 `section_title` 为「数值实验」。公式触发的旧章节主键为 12，主动提交该主键引用此图得到 HTTP 409。两个同名小节分别映射到原文第 26、29 行。脚注在两处被引用，清单只生成一张图，脚注前后原有的两张正文图沿用原标识。

<details>
<summary>展开模型替身实际收到的 lecture_content 全文</summary>

````markdown
# 数值实验

此处讲解目标图。

~~~interactive-block
{"type":" Experiment ","template":"ellipse-rectangle-v1",}
~~~

参见比较[^demo]。

[^demo]: 第一次比较

    ~~~interactive-visual
    <output></output><button>另一组</button>
    <script>function draw(array){document.querySelector("output").textContent=array.join(", ");ProfessorViz.reportState({summary:"交换前",params:{array,pair:array.slice(0,2),positions:[1,2]},metrics:{step:1}})}draw([4,2,5]);document.querySelector("button").onclick=()=>draw([9,3,7])</script>
    ~~~

## 重名
第一次讨论。

## 重名
第二次讨论，也见[^demo]。

~~~interactive-block
{"type":" Experiment ","template":"ellipse-rectangle-v1",}
~~~
````

</details>

**断线与并发。** 在上述库中用同一请求编号发送、丢弃成功响应、原样补发，两次均返回 HTTP 200 和 `chat_id=1`，模型调用 1 次，历史 1 条。另一并发用例在模型执行期间发送相同请求，收到 `request_processing`，完成后补发取回同一条记录，学习档案更新只调度一次。模型明确失败可重试。模拟处理占用过期后，迟到的旧处理者也取回已保存的回答。若进程在模型返回与事务提交之间退出，恢复时可能再次调用供应方，数据库只提交一轮问答。[接口、并发与迁移测试](../tests/test_visual_context.py)

**读数回放。** Chromium 在普通 HTTP 页面分别从脚注图的两帧发送同一个问题。发送后和刷新后展开「查看当时读数」，两条记录显示下表内容。椭圆的手动半宽 2.83 和「定位最大面积」在摘要中都显示 16.000，详情分别显示两种操作及实际面积 15.999990098746938 和 16。[浏览器回归](../frontend/e2e/interactive.spec.ts)

| 摘要 | 数组 | 比较元素 | 比较位置 | 步骤 | 读数来源 |
|---|---|---|---|---|---|
| 交换前 | `[4, 2, 5]` | `[4, 2]` | `[1, 2]` | 1 | 图界面上报 |
| 交换前 | `[9, 3, 7]` | `[9, 3]` | `[1, 2]` | 1 | 图界面上报 |

**模板与升级。** 同一组围栏样例同时覆盖讲义和助手回复。两端均识别类型大小写、两侧空白和字符串外的尾逗号，保留字符串内标点，对未知模板和损坏 JSON 禁用引用。迁移 005 在版本 004 的测试库上保留已有问答，重复启动可正常读取。SQLite 拒绝同课重复的请求编号，允许两门课分别使用同一编号。

**全量回归。** 后端 `python -m pytest -q` 通过 209 项，测试输出 157 条依赖弃用警告。前端 `npm test` 通过 104 项，`npm run lint` 与 `npm run build` 退出码均为 0，`npm run test:e2e` 通过 9 项。后端使用隔离的 SQLite 测试库和计数模型替身，浏览器使用后端接口测试逐项比对过的旧讲义清单。
