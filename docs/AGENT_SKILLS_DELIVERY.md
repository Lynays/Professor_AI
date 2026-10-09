# Agent 与 Skills 重构交付

日期：2026-10-08。分支：`codex/teaching-agent-skills`。
施工标准：`AGENT_SKILLS_STANDARD.md`。

## 交付结果

课程已从七 Agent 的顺序 Crew，改为 CrewAI Flow 编排、独立 Agent 执行与可复用 Skills。问答、练习生成、评分和画像也通过相同执行边界加载 Skills。CrewAI 保留为执行器，当前没有引入 LangGraph、Redis 或第二套业务接口。

原 `main` 引用保持在 `1664129`。重构前未提交的第一阶段与 UI 交付已保存到新分支的基线提交 `c46c743`；本次重构相对于该基线独立审阅。没有合并 main，也没有推送远端。

原有 28 个被 Git 跟踪的 Markdown 文件全部保持字节一致，包含 README、项目定义、前两阶段施工/交付文档和原教学提示词。前端源码也保持字节一致；现有九张业务表和请求/响应模型没有迁移或改名。

## 新结构与职责

```mermaid
flowchart LR
  UI[现有 React 前端] --> API[原 FastAPI 接口]
  API --> Service[业务 Service]
  Service --> Manager[AgentManager]
  Manager --> Flow[LectureFlow]
  Manager --> Invocation[SkillInvocation]
  Flow --> Runtime[AgentRuntime]
  Invocation --> Runtime
  Runtime --> Registry[SkillRegistry]
  Registry --> Skills[11 个 SKILL.md 与只读提示词]
  Runtime --> Agent[CrewAI 独立 Agent]
  Flow --> Store[内部 TaskStore 检查点及事件]
```

| 位置 | 用途 |
| --- | --- |
| `backend/runtime/agent_manager.py` | 对业务服务提供课程、问答、出题、评分、画像能力，框架构造不进入 API 层 |
| `backend/runtime/agent_runtime.py` | 渲染选定 Skill、附加明确上下文、创建隔离 Agent、校验模型结果 |
| `backend/skills/registry.py` | 固定注册 Skill；按需读取正文和原提示词资源；不接受上传的 Skill 或任意路径 |
| `backend/skills/*/SKILL.md` | YAML 名称、说明、能力归属与教学角色；正文定义教学要求和输出格式 |
| `backend/workflows/models.py` | 需求、教材、依赖、大纲、检查报告和版本化课程状态，均为内部类型 |
| `backend/workflows/lecture_flow.py` | 七阶段编排、条件执行、检查点恢复、阶段完成回调 |
| `backend/runtime/task_store.py` | 持久化输入、阶段结果、SSE 事件和恢复凭据，与业务数据库分开 |
| `backend/crews/` | 原构造名称的薄兼容入口，统一委托 AgentManager |

原 `backend/agents/` 和 `backend/tasks/` 中的旧执行类已移除，教学要求迁入新 Skills，原提示词 MD 没有改动。服务不再构造 `Crew` 或 `Process.sequential`。

Skills 按课程设计、教材分析、教学助手、考核和学生建模归类。每次能力执行创建独立 Agent，不复用其他学生请求的会话状态；教学画像仍由原业务数据提供。

## Skills 与字段映射

| Skill | 主要输入/上下文 | 内部输出或沿用模型 |
| --- | --- | --- |
| understand-request | user_request、student_profile | topic、target_audience、teaching_style、depth、special_requirements |
| analyze-material | pdf_content，保留页码 | core_concepts、definitions、formulas、examples、practices、supplementary_materials |
| analyze-dependencies | request、material | required_prerequisites、must_explain_before_main_topic、recommended_order |
| build-outline | student_profile、request、material、dependencies | lesson_flow：title、objective、concepts |
| check-outline | outline、material | coverage_score、ordering_ok、depth_ok、redundancy_found、missing_topics、repair_needed、repair_suggestions |
| repair-outline | outline、review | 与原大纲同结构的 lesson_flow |
| write-lecture | student_profile、request、修订后大纲、material | Markdown 讲义 |
| answer-question | lecture_content、section_title、chat_history、question | Markdown 回答 |
| generate-practice | lecture_markdown | 原 GeneratedPractice，7 题且难度 3/2/2 |
| evaluate-answers | student_answers：原题 ID、题目、参考答案、学生答案 | 原 Evaluation，逐题 score、explanation、improvement |
| update-learning-profile | evidence：原画像、问答、已提交练习 | 原 LearningProfile |

`improvement` 仍遵循原实现作为 AI 内部输出，没有新增前端响应字段。用户偏好优先、画像需要学习证据、空答案 0 分、80 分及格和提交幂等规则均保持。

## 已获授权的行为变化

无 PDF 时直接得到空教材分析，不调用教材 Agent。`repair_needed` 为严格布尔值；为 false 时复制原大纲，不调用修订 Agent。七个 SSE 阶段仍逐一完成，标签和字段保持一致。

| 教材 | 需要修订 | 执行 Agent 的阶段数 |
| --- | --- | --- |
| 无 PDF | 否 | 5 |
| 有 PDF | 否 | 6 |
| 无 PDF | 是 | 6 |
| 有 PDF | 是 | 7 |

这是能力执行次数；真实模型可能因格式转换或 Agent 重试产生额外请求，不能直接等同费用下降比例。

新任务在返回 task_id 前保存输入和上传文件。每个完成阶段将类型化结果和对应 SSE 事件一起提交。启动时读取未完成日志，使用原 task_id、lecture_id、模型配置、偏好快照及 PDF，继续首个未完成阶段。

课程落库已经完成，但 result 事件尚未发出时，恢复只补发原课程结果，保留章节 ID。旧任务没有运行日志时仍标记“服务重启，任务已中断”；版本不兼容或检查点无效的任务明确失败，不生成另一条课程记录。

同时修复了重构边界上的问题：CrewAI LiteAgentOutput 本身也是 Pydantic 模型，需要先提取其业务输出再校验；上传协程取消后释放并发名额；全部七阶段已完成时，交付无需再次加载模型凭据。

## API 兼容性

OpenAPI 与重构前 JSON 快照完全一致。表中列出的接口均沿用现有路径和 DTO；SSE、任务查询与历史列表中未声明在 OpenAPI 的动态 JSON，另由回归测试验证。

| API | 保持的连接与字段 |
| --- | --- |
| POST /api/lecture | multipart prompt、api_key、model、local、pdf；返回 task_id |
| GET /api/lecture/tasks/{task_id} | task_id、lecture_id、status、error |
| GET /api/lecture/stream/{task_id} | init/step/result/error 原 JSON；事件 ID；Last-Event-ID；心跳 |
| GET /api/lecture/{id} 与 /pdf | 原课程详情、章节 ID、问答历史；原 PDF 地址及字节 |
| POST /api/chat | lecture_id、section_id、question → answer；章节及最近问答范围保持 |
| POST /api/practice/generate | lecture_id → practice_id、7 题；不提前暴露参考答案 |
| POST /api/practice/submit | 原 practice_id 和全部题 ID → 原总分、及格状态及逐题结果 |
| /api/profile 与 /learning | 原用户偏好及原学习画像 |
| /api/settings | 原 snake_case 字段，前端 camelCase 映射保持 |
| /api/history/lectures 与 /pdfs | 原 createdAt、PDF 路径及历史排序 |

## 检查点存储与运行约束

SQLite 业务数据库旁创建 `<数据库文件名去扩展名>.workflow/`。默认位置为 `backend/database/professor_ai.workflow/`，其中 `tasks.db` 保存输入、阶段状态和事件；`credentials.key` 为恢复凭据加密密钥。非文件型 SQLite 或其他数据库使用 `STORAGE_DIR/workflow/`。

API Key 不进入 Flow 状态、Skills 或 SSE。任务专用凭据使用 Fernet 加密，本地日志和密钥文件权限为 0600，新目录权限为 0700；终态提交后将凭据字段清空。这些运行文件均被 Git 忽略。运行目录不是一个独立的安全保险库，部署备份需要同时保存业务库、运行日志、密钥、上传 PDF 和讲义文件。

完成任务的事件继续遵循原 1 小时 TTL；过期后请从任务查询或历史课程读取结果。启动时清理过期终态日志。正常关闭服务会等待已接收的生成任务，异常退出依靠检查点恢复。

本次仍为单进程部署，应使用一个 Uvicorn worker。尚未加入跨进程领取锁、分布式队列、多用户鉴权或共享事件总线。中断时正在进行、尚未提交检查点的那个模型阶段可能重新调用，已提交的阶段不重做。出题、问答、评分和画像保留原执行方式，自动重启恢复的范围是课程生成。

CrewAI 固定为本次实测的 1.14.7。该版本 Flow 默认创建 embedding memory，本实现明确关闭自动 memory，沿用原 `memory=False` 的隔离原则。未来升级框架需重新验证这一适配及独立 Agent 输出转换。

## 验收记录

| 验收 | 结果 | 证据 |
| --- | --- | --- |
| 后端回归 | 52 通过：原 25 项及新增 27 项 | evidence/refactor/backend-tests.txt |
| 前端测试 | 13 通过 | evidence/refactor/frontend-tests.txt |
| 前端构建、lint | 均通过 | evidence/refactor/frontend-build.txt、frontend-lint.txt |
| 原有 MD 不变 | 28 个跟踪文件哈希一致 | evidence/refactor/markdown-baseline.json |
| 前端源码不变 | 哈希一致 | evidence/refactor/frontend-baseline.json |
| OpenAPI 不变 | 完全一致 | evidence/refactor/openapi-baseline.json |
| 日常服务与 API 代理 | 5173、8000 及前端 history API 代理均 HTTP 200 | evidence/refactor/live-health.json |
| 浏览器联通 | 课程 → 问答 → 7 题 → 90 分结果；控制台无 warning/error | 下方截图 |

新增测试覆盖四种条件执行、阶段恢复、严格布尔校验、真实 CrewAI 独立 Agent 执行器、全部 HTTP 教学能力、凭据并发创建及加密、原课程/PDF/章节 ID、SSE 重连、提交后中断、旧任务、无效检查点和取消上传。进程恢复测试实际启动子进程，在未完成阶段强制终止后，再启动另一进程继续。

自动化验收和浏览器验收均在临时数据库及确定性模型边界运行，没有调用真实付费模型。真实 OpenRouter/Ollama 的讲解质量、实际费用和长教材表现仍需要使用你的配置做人工验收。现有依赖产生弃用警告，未造成测试失败。

![课程与问答联通验收（模拟模型）](evidence/refactor/lecture-smoke.jpg)

![练习评分联通验收（模拟模型）](evidence/refactor/practice-smoke.jpg)

## 在哪里测试与查看

当前工作区已经位于新分支。日常前后端已启动，打开 **http://127.0.0.1:5173/**，使用原模型设置、课程、问答和练习入口即可；该入口使用实际业务数据库和你的模型配置。临时模拟模型验收服务 5175/8002 已关闭，截图中的 90 分不是对真实模型评分质量的结论。

查看代码：从 `backend/runtime/agent_manager.py`、`backend/workflows/lecture_flow.py` 及任意 `backend/skills/*/SKILL.md` 开始。查看纯重构差异：`git diff c46c743..codex/teaching-agent-skills`。

若本地服务已停止，在本工作区根目录启动后端：

```sh
OTEL_SDK_DISABLED=true CREWAI_DISABLE_TELEMETRY=true .venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

另一终端进入 `frontend` 后启动：

```sh
VITE_API_BASE_URL=/api npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

后端接口文档：**http://127.0.0.1:8000/docs**。当前环境使用 `requirements.txt` 安装运行依赖，其中包含本阶段新增的直接依赖 cryptography 和 PyYAML；开发验证需另行安装 `pytest>=8,<10`。当时实测的具体版本可从本报告对应的历史提交查看。

运行全部后端验收：

```sh
OTEL_SDK_DISABLED=true CREWAI_DISABLE_TELEMETRY=true .venv/bin/python -m pytest tests -q
```

仅验证真实进程中断恢复（使用临时数据库）：

```sh
OTEL_SDK_DISABLED=true CREWAI_DISABLE_TELEMETRY=true .venv/bin/python -m pytest tests/test_agent_skills.py::test_recovery_survives_real_process_kill -q
```

人工验收可分别生成无 PDF、有 PDF 的课程，再进行章节问答与练习提交。检查是否沿用原输入/结果字段，并从历史重新打开课程。真实服务正常关闭会等待任务完成，不需要对真实业务数据手动强制终止进程来验证恢复。

## 后续调整边界

PDF 分块检索、来源引用、多用户隔离、队列扩容、评分证据模型调整和切换 LangGraph 都没有改变现有定义。这些若要推进，应先确定验收指标及字段变化，再获得你的同意并另建施工文档。回退代码前先让生成任务完成；旧版本不读取新检查点，切换到旧版本会按原逻辑标记未完成任务失败。
