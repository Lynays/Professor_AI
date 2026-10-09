# 第一阶段交付报告

交付日期：2026-10-07。施工依据：[第一阶段施工标准](PHASE1_STANDARD.md)。交付内容为当前工作区代码、测试和文档，尚未提交 Git commit、创建 PR 或部署。

## 1. 交付结果

完成第一阶段定义的单进程功能修复。课程生成、受控 PDF 访问、章节/全课问答、练习生成与评分、手工学习偏好和 AI 画像已经形成明确的业务链路。后端以模拟 AI 验证，不代表真实模型教学质量和提供商连通性已验收。

验证结果：**25 项后端回归通过；前端生产构建通过；ESLint 通过；真实浏览器中的模拟 AI 页面流程通过。**

## 2. 按施工编号交付

| 编号 | 完成内容 | 验证与边界 |
| --- | --- | --- |
| P01 | lifespan 绑定；新增字段增量升级；启动标记上次中断任务 | 新库、旧库保留数据、重复升级、重启恢复测试通过；不是完整迁移框架 |
| P02 | 单独 QA Crew；全课与稳定章节 ID；保存问答及时间 | 问答、章节范围、历史真实文本、404 测试通过 |
| P03 | 生成练习改为 JSON；读取讲义文件；保存练习和题目 | 7 题、3/2/2 难度分布、入库、无效输出拒绝测试通过 |
| P04 | 出题、评分拆开；结构化输出模型；保存单题分数和解析 | 完整评分和数据库保存测试通过；总分由服务计算，不采信 AI 总分 |
| P05 | 所有题必须属于本练习且完整、无重复；评分条件更新抢占；重复提交返回既有结果 | 异属 ID、缺题、重复题、并发重复评分、幂等测试通过；重复提交不修改原作答 |
| P06 | 画像引用 evidence JSON；结构化问答和测评；未学习不更新 | 真实证据与手工偏好测试通过；约束是否被真实模型遵守仍需模型评测 |
| P07 | 课程不触发“掌握”推断；问答/测评后独立后台更新画像 | 画像解析失败不改已保存分数；画像失败仅日志，后续证据可触发再次更新 |
| P08 | ContextVar 执行隔离；不修改全局 settings；按已存设置构造后续交互模型 | 并发线程模型隔离测试通过；当前仍为单用户设置 |
| P09 | 统一上传/讲义配置目录；按课程 ID 访问 PDF；限制大小与内容；兼容旧相对路径 | 真 PDF 上传/解析/下载字节一致、非法文件、超限测试通过 |
| P10 | Markdown 解析器跳过代码围栏；返回章节 ID；按标题出现顺序绑定前端节点；问答包含子章节 | 重复/格式化标题与代码块测试通过；浏览器验证同名章节选择 |
| P11 | 统一 applyLecture 恢复正文/PDF/章节/聊天；AbortController 阻止旧请求覆盖；新课保持历史选择 | 浏览器验证历史加载、跨页面恢复、无 PDF 新课清空旧文件 |
| P12 | PDF 历史使用课程 ID；空设置响应保留本地默认；文件名单独返回 | 设置与历史接口核对、浏览器文件名显示通过 |
| P13 | Enter/按钮防重提交；中文输入法合成时不提交；错误状态继续显示；修复时间重复定义 | 类型/构建检查、后端时间测试通过 |
| P14 | 统一导入大小写；旧布局复用当前页面；修复 React 类型；配置 PDF worker 和翻页 | build/lint 通过；浏览器 PDF 文本正常展示；额外修复窄窗口布局 |
| P15 | 核心前端 API 移除 any；后端响应模型对齐；请求验证、可读错误 | OpenAPI 路由导入、接口回归、TS/lint 通过 |
| P16 | 生成任务表；内存事件日志重放/Last-Event-ID；TTL；心跳；限制生成并发；单次模型请求超时 | 事件重放/过期、并发上限测试通过；重启只标记中断，不续跑；无总任务硬超时 |
| P17 | generating/completed/failed 状态；章节和正文路径原子提交；失败回滚及未提交文件清理 | 生成成功与失败状态测试通过；跨磁盘与数据库没有分布式事务 |
| P18 | 资料页加载/编辑偏好；新增学习画像读取；偏好进入教学上下文 | 偏好 API、上下文、浏览器保存通过；两类资料继续区分用户设置与模型推断 |
| P19 | 移除密钥日志和 localStorage 密钥持久化；移除旧持久键；同源/可配置 API；增加忽略规则和示例配置 | 源码核查；数据库仍明文存密钥，且历史跟踪的 .env 不会被 .gitignore 自动解除跟踪 |
| P20 | 实现练习生成、作答、评分/参考答案展示；资料页与课程导航 | 浏览器 7 题作答、90 分通过、资料保存通过，使用模拟 AI |

## 3. 主要架构变化

- `api → service → Crew` 分层保留；新增 interaction_crew，练习的生成和评分各自是单任务 Crew。
- `models/ai_models.py` 定义出题、逐题评分、学习画像结构。CrewAI 请求结构化输出，service 再校验，格式错误返回 502，不保存部分评分。
- 课程生成不依赖画像成功；StudentProfile 更新依据真实学习交互，队列单线程串行更新、最多 32 项待处理，避免并发覆盖。队列满或更新失败会记日志，不影响课程/评分。
- PDF 改为 PyMuPDF 在后台提取带页码文本，再传入教材分析任务，消除启动时 PDFSearchTool 初始化与嵌入模型下载。无 PDF 时明确给出无教材上下文，仍保留 7 步课程流程。
- ModelManager 使用执行上下文状态，各线程分别构建 LLM；模型请求 timeout 默认 180 秒。
- 进度从“取出即消失的 Queue”改为有限事件日志；任务状态存数据库，事件仍仅在单进程内存中。
- LectureService 负责统一课程恢复；前端取消旧详情请求，并在切换时清空旧课程关联状态。
- 根 README 已补充实际启动和验收方式；原 PROJECT_OVERVIEW 保留为修复前基线。

## 4. 接口和数据变化

### API 变化

| 接口 | 第一阶段契约 |
| --- | --- |
| POST /api/chat | JSON：lecture_id 正整数；section_id 可空整数，省略/null 为全课；question 非空字符串。旧标题字符串 section_id 不再支持 |
| POST /api/practice/generate | JSON：`{"lecture_id":1}`；返回 success、message、practice_id 和 questions，不返回标准答案 |
| POST /api/practice/submit | JSON：practice_id、全部题目的 answers；返回保存的逐题评分、解析、参考答案与总分；不自动重新生成练习 |
| GET /api/lecture/{id} | 增加 status、error、sections、pdf_name；pdf_path 为可访问 API 路径，非磁盘路径 |
| GET /api/lecture/{id}/pdf | 新增，application/pdf；按课程记录查文件；不存在为 404 |
| GET /api/lecture/tasks/{task_id} | 新增，返回 task_id、lecture_id、status、error，可用于进度过期/重启后查询 |
| GET /api/lecture/stream/{task_id} | SSE 增加 id 和心跳；支持 Last-Event-ID；已完成任务在 TTL 内可重放 |
| GET /api/history/lectures | 增加 status，仍按创建时间倒序 |
| GET /api/history/pdfs | path 改为可访问 PDF API 路径，id 仍为课程 ID |
| GET /api/profile | 未保存时返回默认值，不再因读取创建空记录；返回字段均字符串 |
| GET /api/profile/learning | 新增，返回 `{"profile":null}` 或包含数组字段的学习画像 |
| GET /api/settings | 无记录仍返回 success:false；前端先判断再更新 |

课程生成仍为 multipart/form-data，首次返回 task_id。生成结果先读取详情恢复章节；pdf_id 不再使用。对于旧前端客户端，chat.section_id 与 practice.generate 是需要同步升级的变更。

### 数据库升级

新增 `generation_tasks` 表（id、lecture_id、status、error、created_at、updated_at）；Lecture 增加 status/error；Practice 增加 status/explanation。已有 SQLite 数据通过 `init_database()` 的加列逻辑保留；旧课程默认 completed、旧练习默认 generated。修复 ChatHistory 创建时间默认值，Profile PUT 更新 updated_at。

章节拆分改进只自动作用于新生成讲义，旧课程的已存章节未批量重建；如需修复旧讲义的代码围栏误拆，需后续提供明确迁移操作。

## 5. 验证证据

### 自动验证

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| `.venv/bin/python -m pytest -q` | 25 passed，7.86 秒 | [后端测试输出](evidence/backend-tests.txt) |
| `npm run build` | TypeScript 和 Vite 构建通过 | [构建输出](evidence/frontend-build.txt) |
| `npm run lint` | 无报错 | [Lint 输出](evidence/frontend-lint.txt) |
| `python -m compileall -q backend tests` | 通过 | 本地执行 |
| `git diff --check` | 通过 | 本地执行 |
| 实际 CrewAI 构建 | QA/出题/评分/画像各 1 Task，课程 7 Task 均可构造 | 本地构造，不 kickoff，不访问提供商 |

测试使用独立临时 SQLite、临时上传和讲义目录，以及确定性的 Crew 替身；未覆盖真实模型回复质量、外部模型 API、Ollama 连通性。测试环境使用 Python 3.13 虚拟环境并继承已有系统依赖，再补装 SQLAlchemy、PyMuPDF 和 pytest。当时验证使用的直接依赖版本可从本报告对应的历史提交查看；当前运行依赖统一维护在 requirements.txt，pytest 由开发者按需单独安装。未完成干净环境的全量依赖重装验证。

测试仍有第三方 httpx TestClient 与 PyMuPDF 的弃用告警；Vite 提示大于 500 kB 的包（主包约 1.15 MB、PDF worker 约 1.05 MB），属于后续资源分包优化项，不影响本次 build 通过。

### 浏览器验证

在临时数据库、模拟模型后端验证：设置保存并进入课程；历史课程加载；PDF worker 渲染文本；带格式和同名标题的章节选择；问答；7 道题生成和作答；评分与参考答案；资料保存；无 PDF 的新课程清空旧文件；从练习返回保持新课程；窄窗口阅读区可见。

临时验证服务不使用真实密钥，不操作用户数据库。验收后停止临时服务。

- [课程与 PDF 页面证据](evidence/phase1-lecture.jpg)
- [资料保存页面证据](evidence/phase1-profile.jpg)

## 6. 剩余限制与下一阶段建议

1. **部署可靠性**：仅单进程。内存事件在重启后消失，数据库任务状态可查，但不自动续跑。需要多进程/多实例时引入持久任务队列和事件存储。
2. **用户与密钥**：没有账号/租户隔离；数据库密钥明文保存并由设置 API 返回；历史已跟踪的 .env 仍需单独解除跟踪，真实密钥若已进入历史需要轮换。不建议当前版本直接作为公开多用户服务。
3. **模型验收**：真实 OpenRouter/Ollama 与教学质量尚未测试；输出不合格时拒绝保存，用户可以重试，未做 service 自动修复重试策略。
4. **画像可靠性**：仅提示词约束证据推断，尚无置信度、证据版本或掌握度计算模型；后台失败不自动重试，界面需刷新读取新画像。
5. **PDF**：只支持可提取文本的 PDF，没有 OCR；扫描件拒绝解析。超过 20 MB 或文本超过 200000 字符拒绝处理。页码保留在 AI 输入中，未建立语义章节到 PDF 页码关系。
6. **数据维护**：加列升级已验证 SQLite；没有 Alembic/版本化迁移、历史章节重建、删除级联、历史分页或课程删除 API。
7. **前端恢复**：讲义历史可恢复，但浏览器刷新后仍需选择课程；进行中的练习表单不持久化；已有练习未提供查询/恢复页面。
8. **性能**：课程仍执行 7 个串行 AI 任务；有单次模型请求超时、生成并发上限，没有任务总时长硬取消。资源分包、上下文裁剪/检索和模型成本评测后续实施。

## 7. 后续交付约定

后续施工继续沿用“标准 → 修改 → 验证 → 独立交付报告”。保留本报告作为阶段记录；新增报告需记录所依据的缺陷编号、新增或变更 API/字段、验证命令和结果、未完成的验收及部署/迁移注意事项。
