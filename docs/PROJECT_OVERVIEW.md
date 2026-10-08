# ProfessorAI 项目结构、字段与 API 说明

> 本文件保留第一阶段修复前的阅读基线，以下“当前”均指当时的源码。第一阶段后的实现与接口变更请参阅 [交付报告](PHASE1_DELIVERY.md)。

> 整理日期：2026-10-07。依据当前仓库源码静态阅读整理。本文描述代码实际行为，并明确区分设计目标、已接线逻辑和未完成实现。未安装依赖、启动服务或调用付费模型，因此不代表端到端运行验证通过。环境配置中的密钥值不收录。

## 1. 项目定位与当前状态

ProfessorAI 是一个 AI 驱动的个性化教学平台：学生输入学习需求、可选上传 PDF，后端通过多个 CrewAI Agent 分析需求、解析教材、设计和修订大纲，生成中文 Markdown 讲义。前端提供讲义阅读、PDF 面板、章节问答和历史课程列表。设计上还包括课后练习、答案评分和学生学习画像反馈。

当前代码的核心是**课程生成 → Markdown 保存 → 章节拆分 → 历史读取**。问答和练习虽然已有接口及部分逻辑，但存在明确的缺失或签名错误；个人资料有两套数据模型，尚未统一。不能把这些模块均视为可用的完整功能。

| 层级 | 技术与作用 |
| --- | --- |
| 前端 | React 19、TypeScript、Vite、React Router；页面与组件 |
| 状态管理 | Zustand；仅模型设置通过 persist 保存到 localStorage |
| HTTP / 进度 | Axios 调用 REST；EventSource 订阅 SSE |
| 内容展示 | react-markdown、remark-gfm、remark-math、rehype-katex；react-pdf 展示 PDF |
| 后端 | FastAPI、Pydantic；路由、请求校验、业务服务 |
| 数据库 | SQLAlchemy + SQLite 默认配置 |
| AI 编排 | CrewAI 的 Agent、Task、Crew；课程任务串行执行 |
| 模型 | OpenRouter 云端模型，或 Ollama 本地模型 |
| PDF 工具 | crewai_tools.PDFSearchTool；配置 sentence-transformer 与 BAAI/bge-small-en-v1.5 嵌入模型 |
| 文件 | 原始 PDF 和生成的 Markdown 存磁盘；数据库保存路径及章节文本 |

这是代码中的 Agent 编排，不是独立部署的多个服务；仓库没有登录、用户表、租户隔离、迁移脚本、自动化测试或部署配置。

## 2. 目录与文件职责

```text
ProfessorAI/
├── README.md                  # 目前仅占位文本
├── .env                       # 环境配置：现有键为 OPENROUTER_API_KEY、MODEL_NAME
├── requirements.txt           # 后端依赖，无版本固定
├── .idea/                     # IDE 项目配置，不参与运行
├── docs/PROJECT_OVERVIEW.md    # 本说明
├── backend/
│   ├── app.py                 # FastAPI 入口、CORS、路由注册
│   ├── config.py              # 环境配置和 storage 目录创建
│   ├── api/                   # lecture/chat/practice/profile/settings/history
│   ├── services/              # 业务操作、AI 调用、文件和数据库写入
│   ├── database/              # 引擎、Session、8 张 ORM 表、建表入口
│   ├── models/                # Pydantic 请求与响应结构
│   ├── core/                  # 模型管理、Agent 工厂、提示词加载、进度队列
│   ├── agents/                # Agent 角色、目标、工具与迭代参数
│   ├── tasks/                 # Task 描述、上下文依赖、预期输出
│   ├── crews/                 # 课程/练习/画像任务编排与统一入口
│   ├── prompts/               # Agent 的 goal/backstory Markdown
│   └── utils/logger.py        # Loguru 文件日志配置，当前业务未引用
└── frontend/
    ├── package.json           # 前端依赖与 dev/build/lint/preview 命令
    ├── package-lock.json      # npm 依赖版本、依赖树、完整性信息
    ├── index.html             # #root 与 main.tsx 入口
    ├── vite.config.ts         # React 插件、5173 端口、/api 代理
    ├── tsconfig*.json         # TypeScript 配置
    ├── eslint.config.js       # TS、React Hooks、React Refresh 规则
    ├── README.md              # Vite 模板说明，非业务文档
    ├── .gitignore             # 忽略 node_modules、dist 等，仅作用于前端目录
    └── src/
        ├── main.tsx           # StrictMode、全局 CSS、React 挂载
        ├── App.tsx            # /、/lecture、/practice、/profile 路由
        ├── pages/             # Home、LecturePage、PracticePage、ProfilePage、Setting
        ├── layouts/           # MainLayout：旧布局，未被路由引用
        ├── api/               # Axios 实例、HTTP DTO 和请求函数
        ├── services/          # API 调用与 store 更新之间的协调
        ├── store/             # 7 个 Zustand store
        ├── components/        # lecture/markdown/pdf/chat/sidebar
        └── styles/            # 按界面区域拆分的 CSS
```

各级 `__init__.py` 目前为空，负责 Python 包组织。

### 2.1 后端调用边界

通常调用链为 `api → services → CrewManager → Crew → Task → Agent → ModelManager`，文件持久化和 ORM 写入在 service 层完成。例外是 `/profile` 路由直接操作 `Profile` 表，没有使用 AI 画像服务。

| 文件 | 关键职责 |
| --- | --- |
| `services/lecture_service.py` | 后台任务、上传文件、课程记录、7 步 SSE、Markdown 和章节保存、触发画像更新 |
| `services/markdown_service.py` | 按标题正则拆分讲义；删除旧章节并重新写入 |
| `services/chat_service.py` | 按课程 ID 和章节标题查内容，尝试调用 QA Crew |
| `services/practice_service.py` | 尝试生成练习、保存作答、评分、判断 80 分是否通过 |
| `services/profile_service.py` | 从讲义、问答和练习推导 `StudentProfile`，生成后续教学上下文 |
| `services/settings_service.py` | 保存/读取 `Settings` 表第一条记录 |
| `core/model_manager.py` | 全局缓存 LLM；切换云端/本地配置 |
| `core/progress_store.py` | task_id 对应线程安全 Queue；DONE 哨兵结束流 |
| `core/prompt_loader.py` | 从 backend/prompts 读取 UTF-8 文件，不存在时抛异常 |
| `core/agent_factory.py` | 创建 Agent；需求理解角色使用此工厂 |
| `agents/base_agent.py` | 其他 Agent 的共同构造逻辑 |

### 2.2 前端页面与组件

| 页面/组件 | 作用与连接情况 |
| --- | --- |
| `Home.tsx` | 读取后端设置、选择模型、输入密钥、切换本地模式；保存后跳转 /lecture |
| `LecturePage.tsx` | 实际课程主界面；侧栏 + 阅读区 + 问答区；选择历史课程时加载正文 |
| `PracticePage.tsx` | 占位页面，尚无生成题目、作答或提交交互 |
| `ProfilePage.tsx` | 仅显示 profileStore 中的 JSON；没有加载资料 API |
| `Setting.tsx` | 占位页面，未注册路由 |
| `MainLayout.tsx` | 旧布局，未使用；还有缺失 ChatWindow 必传 props 等问题 |
| `lecture/lectureInput.tsx` | 学习需求、可选 PDF、调用 LectureService；Enter 提交，Shift+Enter 换行 |
| `lecture/LectureProgress.tsx` | 根据已完成步骤数渲染完成/当前/待执行状态；仅 loading 时显示 |
| `markdown/MarkdownViewer.tsx` | 渲染 Markdown、GFM 与数学公式；自定义 h1～h3 |
| `markdown/MarkdownSection.tsx` | 点击标题设置 selectedSection 并打开 PDF；没有页码定位逻辑 |
| `markdown/MarkdownToolbar.tsx` | 当前讲义标题 |
| `pdf/PDFViewer.tsx` | 根据 currentPDF/currentPage 展示单页；本地 pages 为总页数 |
| `pdf/PDFToolbar.tsx` | 展示文件名、当前页码；没有翻页按钮 |
| `chat/ChatWindow.tsx` | 消息列表、自动滚到底部、折叠；包含 ChatHeader、ChatBubble、ChatInput |
| `chat/ChatInput.tsx` | 提问输入、自动高度、Enter 发送 |
| `chat/ChatBubble.tsx` | 按 user/assistant 展示 Markdown 和公式 |
| `chat/ChatHeader.tsx` | 展示当前 selectedSection；空时文案为 General Question |
| `sidebar/Sidebar.tsx` | 挂载时并发读取课程/PDF 历史；控制左栏折叠 |
| `sidebar/LectureItem.tsx` | 点击设置 currentLectureId，触发 LecturePage 加载 |
| `sidebar/PDFItem.tsx` | 实际导出 PDFList，只接收文件名数组，未接线 PDF 点击加载 |

`services/practiceService.ts`、`profileService.ts` 和 `settingsService.ts` 主要转发 API；`lectureService.ts` 管理生成进度、讲义及历史写入；`chatService.ts` 先加入用户消息，收到结果后加入 AI 消息，失败则加入通用错误提示。

## 3. 主要业务流程

### 3.1 课程生成

```mermaid
sequenceDiagram
    participant UI as LectureInput / LectureService
    participant API as FastAPI
    participant Worker as 后台线程
    participant Crew as LectureCrew
    participant DB as SQLite / 文件
    UI->>API: POST /api/lecture（FormData）
    API->>API: 建立 task_id、Queue；读取上传字节
    API-->>UI: task_id
    API->>Worker: asyncio.create_task + to_thread
    UI->>API: GET /api/lecture/stream/{task_id}
    Worker->>DB: 保存 PDF；创建 Lecture
    Worker->>Worker: 配置模型；读取已有 AI 学习画像
    Worker->>Crew: kickoff(user_request, pdf_path, student_profile)
    Worker-->>UI: SSE init；每个任务完成后发 step
    Crew-->>Worker: 最终 Markdown
    Worker->>DB: 写 outputs/{id}.md；保存 LectureSection
    Worker->>DB: ProfileCrew 更新 StudentProfile
    Worker-->>UI: SSE result 或 error；DONE
    UI->>UI: 更新讲义、历史、PDF 路径；清空聊天
```

1. `generate_stream()` 先创建目录和队列，并在请求内完整读取上传文件；因此上传耗时和文件大小仍影响初始请求。
2. 后台使用独立 `SessionLocal()`，不复用已结束请求的 Session。
3. PDF 文件名为 `{uuid}_{原始文件名}`；课程 title 是 `prompt[:40].strip()`，不是 AI 生成标题。
4. 课程记录在 AI 执行前已经提交，所以生成失败也可能出现在历史中。
5. `ProfileService.get_context()` 只读 AI `StudentProfile`，不读取手工 `Profile`。
6. 每个 task 完成才发对应 `step`；不是 token 流，也不是步骤开始事件。
7. 讲义写盘、章节保存后，额外执行 ProfileCrew。这个耗时没有独立进度步骤，7 步全完成仍可能等待。
8. 画像失败会让整体发 `error`；已保存的课程/章节不会自动撤销。
9. SSE 消费 DONE 后移除队列；前端收到 result/error 就关闭 EventSource。

### 3.2 Markdown 章节拆分与问答

`split_sections()` 使用 `^(#{1,6})\s+(.*)$`：标题文字作为 title，`#` 数量作为 level，出现次序从 1 开始作为 order；content 是该标题后直到下个标题前的文本，不包含标题本身。第一个标题前的文本被忽略；代码围栏里的 `# 标题` 也可能被误识别；父章节不会自动包含子章节内容。

前端仅 h1～h3 可点击，将标题文本存入 `pdfStore.selectedSection`。`POST /chat` 的 `section_id` 实际是**章节标题字符串**，不是 `lecture_sections.id`。后端按 `lecture_id + title` 查第一条记录，重复标题会产生歧义。

当前问答链在 `CrewManager.qa()` 处缺失实现；没有选章节时也没有“全课问答”回退。没有保存 ChatHistory 的代码。

### 3.3 历史恢复

Sidebar 挂载时读取 `/history/lectures` 和 `/history/pdfs`。LectureItem 改变 currentLectureId 后，LecturePage 请求详情并更新 lectureStore 的 id/title/markdown。虽然后端详情包含 PDF 和 chats，当前页面未将其恢复到 pdfStore/chatStore，也未重置旧章节。因此切换课程可能保留上一课程的 PDF、章节和聊天。

### 3.4 练习与画像的设计链

练习设计为 `ComprehensionChecker → AnswerEvaluator → StudentModeler`，要求 7 道题（3 易、2 中、2 难）。Service 设计了保存答案、总分达到 80 则通过、未通过重新出题、通过后更新画像。

但当前 service 不创建 Practice/PracticeQuestion，调用 Crew 的参数、讲义字段、输入和输出均不匹配，页面也未接线，不能运行为完整练习流程。详见第 9 节。

## 4. 数据库字段字典

来源：`backend/database/models.py`。默认 SQLite 文件是 `backend/database/professor_ai.db`。没有 ORM relationship；只有章节和练习题有显式 ForeignKey，没有定义级联删除。除主键与练习题明确的非空列外，其他列未显式限制非空。

### 4.1 Settings → settings

| 字段 | SQLAlchemy 类型 | 用处 |
| --- | --- | --- |
| id | Integer PK | 设置记录 ID；服务只读取第一条 |
| api_key | Text | OpenRouter 密钥，明文保存并由 GET 返回 |
| model_name | String(128) | 模型标识 |
| use_local_model | Boolean，默认 false | 是否使用 Ollama |

注意：数据库 Settings 与 `config.py` 中环境 Settings 是两个不同对象。保存数据库设置不会调用 ModelManager.configure；课程请求才用传入值修改运行时配置。

### 4.2 Lecture → lectures

| 字段 | 类型 | 用处 |
| --- | --- | --- |
| id | Integer PK | 课程主键，也用作输出文件名与 PDF 历史 ID |
| title | String(255) | 输入需求前 40 字去首尾空白 |
| prompt | Text | 原始学习需求 |
| markdown_path | Text | Markdown 文件路径，当前为 outputs/{id}.md |
| pdf_path | Text | 可选上传文件路径，当前为 uploads/{uuid}_{filename} |
| created_at | DateTime，默认 datetime.utcnow | 创建时间；无时区，API 直接转字符串 |

**Lecture 没有 markdown、status、updated_at 或 pdf_id 字段。** 正文在文件中，不直接存在本表。

### 4.3 LectureSection → lecture_sections

| 字段 | 类型 | 用处 |
| --- | --- | --- |
| id | Integer PK | 章节记录 ID，目前问答接口不用此 ID |
| lecture_id | Integer FK → lectures.id | 所属课程 |
| title | Text | Markdown 标题，也是问答匹配键 |
| level | Integer | 标题层级，1～6 |
| order | Integer | 从 1 起的出现次序 |
| content | Text | 此标题下、下一标题前的文本 |

保存课程章节时先删除该课程旧章节，重新插入并提交。

### 4.4 ChatHistory → chat_history

| 字段 | 类型 | 用处/当前状态 |
| --- | --- | --- |
| id | Integer PK | 问答记录 ID |
| lecture_id | Integer，无 FK | 所属课程 |
| section | String(255) | 章节标识，意图用于保存标题 |
| question | Text | 学生问题 |
| answer | Text | AI 回复 |
| status | String(20) | 未被业务使用 |
| created_at | DateTime | 类中定义了两次；后一次覆盖带 utcnow 默认值的前一次，实际无默认值 |
| updated_at | DateTime | 未被业务使用，无默认值 |
| markdown | Text | 未被业务使用；不是 Lecture 的正文列 |

历史详情会读取该表，画像服务也查询该表，但当前 chat_service 不写入。

### 4.5 Profile → profile（手工资料）

| 字段 | 类型 | 用处 |
| --- | --- | --- |
| id | Integer PK | 资料记录 ID；接口只取第一条 |
| nickname | String(64) | 昵称 |
| major | String(128) | 专业 |
| language | String(32) | 偏好教学语言 |
| difficulty | String(32) | 偏好难度 |
| learning_style | String(64) | 学习方式 |
| strengths | Text | 擅长领域；接口要求字符串 |
| weaknesses | Text | 薄弱领域；接口要求字符串 |
| updated_at | DateTime，默认 utcnow | 初建时间；无 onupdate，PUT 也没有手工更新时间 |

`/profile` 首次 GET 会新建空记录，因此业务字段可能返回 null。此资料目前没有进入课程上下文。

### 4.6 StudentProfile → student_profile（AI 学习画像）

| 字段 | 类型 | 用处 |
| --- | --- | --- |
| id | Integer PK | 画像 ID；服务只取第一条 |
| mastered | Text | 已掌握概念；AI 数组经 json.dumps 保存 |
| weak | Text | 薄弱概念；JSON 数组字符串 |
| misconceptions | Text | 常见误解；JSON 数组字符串 |
| learning_style | Text | AI 推断学习风格 |
| preferred_examples | Text | 偏好的例子/解释方式 |
| difficulty | Text | 推荐教学深度/难度 |
| teaching_speed | Text | 推荐教学速度 |
| updated_at | DateTime，默认/onupdate utcnow | 创建/变更时间 |

get_context() 将这些值拼为文本给需求理解、大纲和讲义任务。没有对外读取该表的专用 API；`/profile` 返回的是另一张表。

### 4.7 Practice → practice

| 字段 | 类型 | 用处 |
| --- | --- | --- |
| id | Integer PK | 一次练习 ID |
| lecture_id | Integer，无 FK | 关联课程 |
| total_score | Float，默认 0 | 总分；设计为百分制 |
| passed | Boolean，默认 false | total_score >= 80 时通过 |
| created_at | DateTime，默认 utcnow | 创建时间 |

### 4.8 PracticeQuestion → practice_questions

| 字段 | 类型 | 用处 |
| --- | --- | --- |
| id | Integer PK、index=True | 题目 ID |
| practice_id | Integer FK → practice.id，非空 | 所属练习 |
| difficulty | String(20)，非空 | easy/medium/hard 是提示词约定，数据库未做枚举限制 |
| knowledge_point | Text | 对应知识点；当前出题 expected_output 未包含此键 |
| question | Text，非空 | 题干 |
| reference_answer | Text | 标准答案 |
| student_answer | Text | 学生答案，submit 中尝试保存 |
| score | Float | 单题分数，当前提交逻辑未写入 |
| explanation | Text | 单题解析，当前提交逻辑未写入 |

## 5. API 实际契约

统一业务前缀 `/api`，根探活接口除外。当前没有认证、统一错误封装或通用成功返回体。路由没有声明 `response_model`，Pydantic response 文件不能直接当成所有接口的真实响应。

| 方法 | 完整路径 | 输入 | 实际返回/作用 |
| --- | --- | --- | --- |
| GET | / | 无 | name、status |
| POST | /api/lecture | multipart/form-data | task_id；启动后台生成 |
| GET | /api/lecture/stream/{task_id} | 路径 task_id:string | text/event-stream |
| GET | /api/lecture/{lecture_id} | 路径 lecture_id:int | 讲义详情和问答列表 |
| GET | /api/history/lectures | 无 | 课程历史数组，时间倒序 |
| GET | /api/history/pdfs | 无 | 有 pdf_path 的课程映射为 PDF 历史数组 |
| POST | /api/chat | JSON ChatRequest | answer；当前 QA Crew 缺失 |
| POST | /api/practice/generate | 查询参数 lecture_id:int | 直接返回 Crew 结果；当前实现断裂 |
| POST | /api/practice/submit | JSON PracticeSubmitRequest | passed、score，未通过还返回 new_practice；当前实现断裂 |
| GET | /api/profile | 无 | 手工 Profile 的 7 个字段；无记录会创建 |
| PUT | /api/profile | JSON ProfileUpdateRequest | success:true |
| GET | /api/settings | 无 | 有设置返回 success 和 3 字段；无设置 success:false |
| POST | /api/settings | JSON SettingsRequest | success:true |

FastAPI 默认文档路由为 `/docs`、`/redoc`、`/openapi.json`；不是自定义业务接口。

### 5.1 创建课程与 SSE

POST /api/lecture 的实际字段：

| 字段 | 类型/位置 | 必填 | 说明 |
| --- | --- | --- | --- |
| prompt | string / Form | 是 | 学习需求；后端没有非空字符串约束 |
| api_key | string / Form | 是 | 本次任务模型密钥；本地模式也保留此表单参数 |
| model | string / Form | 是 | 模型名，由 ModelManager 添加提供商前缀 |
| local | boolean / Form | 是 | 前端序列化为 "true" 或 "false" |
| pdf | UploadFile / File | 否 | PDF 上传；后端未校验 MIME、扩展名或大小 |

响应：`{"task_id":"UUID"}`。它不是 lecture_id，也不是讲义正文。

SSE 每条消息是 `data: {JSON}\n\n`，无自定义 event 名、id、retry 或心跳：

```json
{"type":"init","steps":["正在理解你的学习需求","正在阅读并解析PDF内容","正在分析知识点依赖关系","正在构建课程大纲","正在检查大纲质量","正在优化课程大纲","正在生成完整讲义内容"]}
{"type":"step","index":0,"total":7,"label":"正在理解你的学习需求"}
{"type":"result","data":{"success":true,"message":"Lecture generated.","id":1,"title":"学习需求摘要","markdown":"# 讲义\n正文","markdown_path":"outputs/1.md","pdf_path":null,"pdf_name":null,"created_at":"时间字符串"}}
{"type":"error","message":"错误信息"}
```

| SSE 字段 | 含义 |
| --- | --- |
| type | init/step/result/error |
| steps | 7 个步骤的完整文案 |
| index | 已完成任务的零基序号，0～6 |
| total | 任务总数，7 |
| label | 对应完成任务的文案，虽然写着“正在”，触发时间是任务完成 |
| data | LectureResponse 序列化结果，仅 result 有 |
| message | 错误字符串，仅 error 有；与 result.data.message 不同 |

找不到 task_id 时仍是 SSE 响应，发送 `{"type":"error","message":"task not found"}`，不是 HTTP 404。流结束的 DONE 对象仅服务端内部使用，不发送到前端。

### 5.2 课程详情与历史

GET /api/lecture/{lecture_id} 返回：

```json
{
  "id": 1,
  "title": "课程标题",
  "markdown": "# 正文",
  "pdf_path": "uploads/uuid_教材.pdf",
  "created_at": "时间字符串",
  "chats": [{"question": "问题", "answer": "答案"}]
}
```

不存在课程：HTTP 404，detail 为 `Lecture not found`。正文文件不存在则 markdown 为 `""`；其他读文件异常未捕获。chats 按 created_at 升序，不返回 section 或聊天记录 ID。

GET /api/history/lectures 返回 `[{"id":1,"title":"标题","createdAt":"时间字符串"}]`；这里时间键是 camelCase `createdAt`，详情和 SSE 用 `created_at`。

GET /api/history/pdfs 返回 `[{"id":1,"filename":"教材.pdf","path":"uploads/uuid_教材.pdf"}]`。id 是 Lecture.id，没有 PDF 表；显示名去掉文件名第一个 `_` 前的部分。

### 5.3 问答

请求：`{"lecture_id":1,"section_id":"章节标题","question":"请解释这个概念"}`，三项必填。响应设计：`{"answer":"AI 回复"}`，没有 success 或 section。

未找到章节时抛 `ValueError("Section not found.")`，未转换成 HTTPException；通常表现为服务端错误。找到章节后调用不存在的 `CrewManager.qa()`，也会失败。请求输入到 QA Crew 的键设计为 lecture_content、section_title、question。

### 5.4 练习

生成：`POST /api/practice/generate?lecture_id=1`，无 JSON 请求体要求。前端目前将 lecture_id 放进 JSON，和后端不匹配，缺查询参数时会被校验为 422。

提交请求：

```json
{"practice_id":1,"answers":[{"question_id":10,"answer":"学生答案"}]}
```

practice_id、answers 及每项的 question_id、answer 均必填；没有限制答案数量。设计返回通过时 `{"passed":true,"score":85}`，未通过时 `{"passed":false,"score":60,"new_practice":...}`。不能据此认为当前实际能够返回评分。

### 5.5 设置与资料

POST /api/settings 请求三个必填字段：`{"api_key":"占位值","model_name":"模型标识","use_local_model":false}`。

GET /api/settings 有记录返回同三字段和 success:true；无记录仅 `{"success":false}`。前端 loadSettings() 无条件将三字段映射为 apiKey/model/local，未判断 success，所以空数据库可能用 undefined 覆盖本地默认设置。

PUT /api/profile 必填字段：nickname、major、language、difficulty、learning_style、strengths、weaknesses，均为 string，没有枚举或长度校验。GET 返回这七字段，无 success，也没有 id/updated_at；首次返回可能全为 null。

### 5.6 请求/响应模型与真实 API 的差异

`request_models.py`：

| 模型 | 字段 | 使用情况 |
| --- | --- | --- |
| LectureRequest | prompt、api_key、model_name、use_local_model | 未使用；实际 /lecture 用 Form 的 model/local |
| ChatRequest | lecture_id:int、section_id:str、question:str | /chat 使用 |
| SettingsRequest | api_key:str、model_name:str、use_local_model:bool | POST /settings 使用 |
| ProfileUpdateRequest | 七个资料字符串字段 | PUT /profile 使用 |
| PracticeAnswer | question_id:int、answer:str | PracticeSubmitRequest 的列表元素 |
| PracticeSubmitRequest | practice_id:int、answers:List[PracticeAnswer] | /practice/submit 使用 |
| QARequest | lecture_id:int、section:Optional[str] 默认空串、question:str | 未使用；和 ChatRequest 的 section_id 不同 |

`response_models.py`：

| 模型 | 字段 | 使用情况 |
| --- | --- | --- |
| ApiResponse | success:bool 必填，message:str 默认空串 | 以下响应模型的父类；非全局路由包装 |
| LectureResponse | id、title、markdown、markdown_path、created_at；pdf_path/pdf_name 可空 | 实际用于 SSE result.data |
| ChatResponse | answer，section 可空 | 未使用；实际 /chat 无父类字段 |
| SettingsResponse | api_key、model_name、use_local_model | 未使用 |
| ProfileResponse | 七个手工资料字段 | 未使用；真实 GET 允许返回 null |
| PracticeQuestionResponse | id、difficulty、knowledge_point、question | 未使用；设计上不暴露标准答案 |
| PracticeGenerateResponse | practice_id、questions | 未使用；实际 service 直接返回 Crew 输出 |
| PracticeSubmitResponse | score、passed、explanation | 未使用；实际 service 返回中没有顶层 explanation |
| StudentProfileResponse | mastered、weak、misconceptions、learning_style、preferred_examples、difficulty、teaching_speed，均字符串 | 未使用；没有对应路由 |

## 6. AI Agent、任务与提示词

### 6.1 Agent 配置

BaseProfessorAgent 和 AgentFactory 都设置 verbose=True，默认 max_iter=5、max_rpm=12，LLM 来自 ModelManager。max_iter 是 Agent 的执行迭代限制；max_rpm 是 Agent 的请求速率参数，不是全站总限流。

| Agent 文件 | role | max_iter | 目标/来源 |
| --- | --- | --- | --- |
| request_understander.py | Request Understander | 3 | request/goal.md + backstory.md；使用 AgentFactory |
| pdf_reader.py | PDF Reader | 8 | 角色说明内嵌；唯一配置 PDFSearchTool 的 Agent |
| dependency_analyzer.py | Dependency Analyzer | 5 | dependency/* |
| outline_builder.py | Outline Builder | 5 | outline/* |
| outline_checker.py | Outline Checker | 5 | checker/* |
| repair_agent.py | Outline Repair Specialist | 5 | repair/* |
| lecturer.py | Professor | 15 | lecturer/* |
| comprehension_checker.py | Comprehension Checker | 5 | practice/* |
| answer_evaluator.py | Answer Evaluator | 5 | evaluator/* |
| student_modeler.py | Student Modeler | 5 | stu/* |

课程 Crew 设置 process=sequential、memory=False；练习 Crew 设置 memory=True；画像 Crew 为单 Agent/Task、memory=False。所有 Crew 都 verbose=True。

### 6.2 课程 7 个任务的字段

以下结构来自 Task.expected_output，是给 LLM 的格式提示；没有 output_pydantic、output_json 或业务层 JSON 校验，不能视为强约束 DTO。

| 顺序 / Task 文件 | 显式输入与 context | 预期输出字段及用途 |
| --- | --- | --- |
| 1 request_understand_task.py | user_request、student_profile | topic 主题；target_audience 对象/水平；teaching_style 风格；depth 深度；special_requirements 特殊要求数组 |
| 2 pdf_reader_task.py | pdf_path | core_concepts 核心概念；definitions 定义；formulas 公式；examples 示例；practices 练习；supplementary_materials 补充材料，均数组 |
| 3 dependency_analysis_task.py | context=[PDF 任务] | required_prerequisites 前置概念；must_explain_before_main_topic 需先解释的基础；recommended_order 推荐顺序，均数组 |
| 4 outline_builder_task.py | student_profile；context=[需求、PDF、依赖] | lesson_flow 数组；每项 title 标题、objective 教学目标、concepts 概念数组 |
| 5 outline_checker_task.py | context=[大纲、PDF] | coverage_score 覆盖度；ordering_ok 顺序合理；depth_ok 深度合理；redundancy_found 是否冗余；missing_topics 缺失主题；repair_needed 是否修复；repair_suggestions 建议 |
| 6 repair_task.py | context=[大纲、检查] | 修复后的大纲文本；无需修复则返回原大纲，无固定 JSON schema |
| 7 lecturer_task.py | student_profile；context=[原大纲、修复、需求] | 完整中文 Markdown 讲义 |

讲义强调循序解释、先讲前置知识、说明“为何存在”，避免仅罗列定义。LecturerTask 明确要求中文，任务文本和 Agent goal 对“显式要求其他语言”的表达不完全一致；手工 Profile.language 当前不参与这条链。

PDF 可选，但课程 Crew 无条件运行 PDF Task 和依赖分析 Task，没有无文件分支；pdf_path=None 的行为仍需实际验证。PDFSearchTool 在模块导入时构造，潜在模型下载/工具初始化会影响服务启动；仅通过 Task 文本传入路径，未在业务层实现独立的 PDF 全文提取或章节页码映射。VECTOR_DIR 配置未传给此工具。

### 6.3 练习及画像任务输出字段

| Task | 输入/上下文 | 预期字段 |
| --- | --- | --- |
| ComprehensionCheckTask | 外部 lecturer_task context | questions 数组；每项 difficulty、question、reference_answer；3 易/2 中/2 难 |
| AnswerEvaluationTask | student_answers 占位符；question_task context | overall_score 总分；questions 数组含 score、correct、explanation、improvement |
| StudentModelerTask | evaluation_task context | mastered、weak、recommended_difficulty、learning_style |
| StudentProfileTask | 描述泛指历史资料/讲义/问答/练习，但没有变量占位符或 context | mastered、weak、misconceptions 数组；learning_style、preferred_examples、difficulty、teaching_speed 字符串 |

ProfileService 传入 old_profile、lecture、chat_history、practice，但 StudentProfileTask 没有把这些键引用到 description。不能认为传给 kickoff 的字典自动就成为 Agent 可读的正文。此外 `str(chats)`/`str(questions)` 是 ORM 对象列表字符串，并非结构化的问答、答案与分数。

### 6.4 提示词资产

request、dependency、outline、checker、repair、lecturer、practice、evaluator、stu 的 goal/backstory 被对应 Agent 使用。`prompts/lecture.md` 和 `prompts/practice3/*` 当前无引用。dependency/backstory 的内容偏考试设计，practice/backstory 偏需求理解，与角色目标存在不一致；practice3 内容也像 request 的副本。更改 AI 行为时需同时查看 prompts 和 tasks，因为约束分布在两处。

## 7. 前端状态字段与映射

### 7.1 Store 数据字段

| Store | 字段、初值与用途 |
| --- | --- |
| lectureStore | id=0 当前课程；title=""；markdown=""；loading=false；progress={steps:[],completedCount:0,error:null} |
| pdfStore | currentPDF="" 文件路径；currentPage=1；selectedSection="" 章节标题；showPDF=false 面板开关 |
| chatStore | messages=[]；每项 role 为 user/assistant、content 为字符串 |
| historyStore | lectures=[]（id/title/createdAt）；pdfs=[]（id/filename/path）；currentLectureId/currentPDFId 初值 undefined |
| settingsStore | settings={apiKey:"",model:"",local:false}；persist 键 professorai-settings，整个设置保存在 localStorage |
| profileStore | profile 初值 undefined；loading=false；Profile={learningStyle:string,level:string,weaknesses:string[],strengths:string[]} |
| practiceStore | practiceId 初值 undefined；passed=false；score=0 |

### 7.2 Store 动作

| Store | 动作与细节 |
| --- | --- |
| lectureStore | setLecture、setLoading、setProgressSteps、advanceProgress、setProgressError、resetProgress、clear；advanceProgress 计数不超过 steps.length；clear 不重置 loading |
| pdfStore | setPDF、setPage、setSection、open、close；setPDF 不重置页码/章节，也不自动打开面板 |
| chatStore | addMessage 追加；clear 清空 |
| historyStore | set/add/remove/selectLecture、set/add/remove/selectPDF、clear；add 插到头部；remove 只删浏览器内数组，无后端删除接口 |
| settingsStore | update 合并 Partial<Settings>，自动持久化 |
| profileStore | setProfile、updateProfile、setLoading、clear；profile 不存在时 updateProfile 不会新建 |
| practiceStore | setResult(id,score,passed)；没有题目和答案状态 |

除 settingsStore 外，刷新页面都会丢失内存状态。课程/PDF 历史会在 Sidebar 挂载后重新请求。

### 7.3 前后端命名对照

| 前端字段 | API 字段 | 说明 |
| --- | --- | --- |
| settings.apiKey | api_key | settings API 双向映射 |
| settings.model | model_name（设置）/model（创建课程） | 两个接口键名不同 |
| settings.local | use_local_model（设置）/local（创建课程） | boolean，课程用 FormData 字符串 |
| history.lectures[].createdAt | createdAt（历史）/created_at（生成结果） | lectureService 主动映射 |
| pdfStore.currentPDF | pdf_path / PDF 历史 path | 是文件路径，目前不是可访问下载 URL |
| pdfStore.selectedSection | section_id | 标题字符串，名称容易误导 |
| history.pdfs[].id | PDF 历史 id = Lecture.id | 生成后却读取 result.pdf_id，后端未提供该字段 |
| profile.learningStyle / level | learning_style / difficulty | 当前没有转换实现 |
| profile.strengths / weaknesses | strengths / weaknesses | 前端数组，手工资料接口字符串，当前没有转换实现 |

### 7.4 组件局部字段

Home 的 open/selectRef 管理模型下拉菜单；LectureInput 的 prompt/pdf/fileInput 管理本次请求，成功后清空；LecturePage.chatCollapsed、Sidebar.collapsed 管理面板折叠；PDFViewer.pages 保存总页数；ChatInput.prompt/textareaRef 管理文本和高度；ChatWindow.bottomRef 用于自动滚动。

首页模型选项硬编码为 openai/gpt-5.5、anthropic/claude-sonnet-4、google/gemini-2.5-pro、deepseek/deepseek-r1。这是源码字符串清单，不是已验证的服务商可用模型列表。本地模式仍使用相同下拉框，没有自由输入 Ollama 模型名的 UI。

### 7.5 样式组织

全局入口 globals.css 按以下顺序导入：base → sidebar → chat-input → markdown → pdf → chat → lecture-input → lecture-page-layout → home → model-select → markdown-body → lectureProgress。

base 管理重置、全局背景及旧布局；sidebar 管理左栏；chat/chat-input 管理问答区；markdown/markdown-body 管理阅读与排版；pdf 管理文档面板；lecture-input 管理课程输入卡；lecture-page-layout 管理主界面布局和 CSS order；home/model-select 管理首页。CSS 使用渐变、圆角和 backdrop-filter。

存在同名选择器覆盖，导入顺序会影响最终布局，例如 leftSidebar 与 rightSidebar；视觉上的“阅读区 → 进度 → 输入区”由 order 控制，并非 JSX 书写顺序。lecture-progress.css 与 lectureProgress.css 内容相同，当前仅后者导入。还有 `maa-height` 拼写、`calc(80%+8px)` 运算符空格等样式问题。

## 8. 配置、依赖与运行入口

### 8.1 环境配置字段

| 字段 | 默认值 | 使用情况 |
| --- | --- | --- |
| OPENROUTER_API_KEY | 空字符串 | 云端 LLM 密钥；课程请求会覆盖运行时值 |
| OPENAI_API_KEY | 空字符串 | 当前 ModelManager 未使用 |
| MODEL_NAME | 空字符串 | 模型标识，运行时可覆盖 |
| USE_LOCAL_MODEL | false | 是否选 Ollama |
| OLLAMA_BASE_URL | http://localhost:11434 | 本地服务地址 |
| DATABASE_URL | sqlite:///{backend绝对路径}/database/professor_ai.db | SQLAlchemy 引擎 |
| STORAGE_DIR | backend/storage | config 导入时创建 |
| UPLOAD_DIR | backend/storage/uploads | config 创建；LectureService 未使用该配置 |
| MARKDOWN_DIR | backend/storage/markdown | config 创建；LectureService 未使用该配置 |
| VECTOR_DIR | backend/storage/vectors | config 创建；未显式接入 PDF 工具 |
| PROFILE_DIR | backend/storage/profile | config 创建；画像实际存数据库 |

ModelManager 默认创建 `openrouter/{MODEL_NAME}`，base_url 固定为 https://openrouter.ai/api/v1；本地创建 `ollama/{MODEL_NAME}`。configure 修改共享 settings 并清空 `_llm` 缓存，不写回 .env，也不保存数据库设置。多请求同时更改模型可能互相影响。

注意路径有两套：config 基于 backend 绝对路径；LectureService 基于启动工作目录的 uploads/outputs；logger 基于工作目录 logs/backend.log，rotation=10 MB、retention=10 days。后续统一路径时需要兼顾已存在的数据库记录。

### 8.2 运行方式（依据入口整理，未实测）

从仓库根目录启动后端，保证 backend 包导入与 uploads/outputs 相对路径一致：

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m backend.database.init_db
python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

目前 app.py 定义了创建表的 lifespan 函数，但没有在 FastAPI(...) 中传入 `lifespan=lifespan`。所以不能依赖当前 app 自动建表；上面的显式 init_db 是独立建表入口。没有 schema migration，create_all 不会升级已有表结构。

前端：

```bash
cd frontend
npm ci
npm run dev
```

Vite 端口 5173，/api 代理到 127.0.0.1:8000；但 Axios 实际硬编码绝对地址 http://127.0.0.1:8000/api，因此当前 REST 和 SSE 不经过该代理。Axios timeout=1800000 毫秒（30 分钟），此值不限制独立 EventSource。

前端脚本：build 为 `tsc -b && vite build`，lint 为 `eslint .`，preview 为 `vite preview`。tsconfig.json 引用 tsconfig.node.json，tsconfig.app.json 目前没有被根配置 references 引用。IDE 配置记录 Python 3.13，但项目未声明受支持的 Python 版本范围。

### 8.3 依赖与文件保护现状

requirements.txt 包含 FastAPI/Uvicorn、CrewAI/crewai_tools、SQLAlchemy、Pydantic/pydantic-settings、dotenv、multipart、aiofiles、Loguru、ChromaDB、PyMuPDF、markdown、httpx、openai、sentence-transformers；未固定版本。部分依赖只供下游工具使用，源码没有直接调用。

前端 package.json 声明 React 19.2.7、Vite ^8.1.1、TypeScript ~6.0.2 等版本；锁文件记录具体安装版本。framer-motion、lucide-react、react-syntax-highlighter 当前没有业务引用。KaTeX CSS 被组件直接导入，但 katex 未直接列在 package.json（锁文件有该包），存在依赖传递安装布局的耦合。

仓库没有根 .gitignore，前端 .gitignore 不保护根目录 .env、uploads、outputs、logs 或 backend 数据库。当前 .env 已在 Git 跟踪清单中；本文不复制其值。课程输入组件还会 console.log 整个 settings，包含 apiKey。

## 9. 已发现的实现缺口与影响

以下是静态源码能够定位的问题；本次未修复。

| 问题 | 来源 | 影响 |
| --- | --- | --- |
| lifespan 没绑定到 FastAPI | backend/app.py | 新环境启动不会走该函数自动建表 |
| QA Crew 缺失 | chat_service.py 调 CrewManager.qa；crew_manager.py 无该方法 | 章节匹配成功后仍无法问答 |
| 无全课问答回退 | chat_service.py | 未选章节也会因找不到 Section 失败 |
| 问答未持久化 | chat_service.py | chats 历史与画像缺少真实问答输入 |
| Practice 调用签名错误 | service 调 CrewManager.practice()，该方法必需 lecturer_task | 无法构建练习 Crew |
| Lecture.markdown 不存在 | practice_service.py | 修复上述签名后仍无法读取课程正文 |
| 练习接口参数错位 | frontend/api/practice.ts 与 backend/api/practice.py | 前端 JSON 不满足后端必填查询参数 |
| 未保存出题结果 | practice_service.generate | 没有 practice_id、题目 ID 和可提交的题库记录 |
| 评分输入/输出错位 | submit 只传 practice_id；Task 要 student_answers；又用 result["overall_score"] | 未解析结构化输出；Crew 最后 Task 实际是学生建模，不是评分 |
| 作答未校验题目所属练习 | submit 仅按 question_id 查询 | 可修改其他练习的题目答案 |
| 单题评分结果未保存 | submit_answers | score/explanation 字段未更新 |
| 画像上下文未嵌入 Task | StudentProfileTask 与 ProfileService.update | 历史数据并未在任务描述中明确交给模型 |
| 画像传 ORM 对象字符串 | profile_service.py | 缺实际问题、答案、评分等可读内容；只取首个练习 |
| 画像 JSON 无稳健解析 | json.loads(str(result))、直接索引字段 | 代码围栏/字段缺失/类型异常都可能让课程最终报错 |
| 两套 Profile 未衔接 | 手工 Profile、AI StudentProfile、前端 Profile DTO | 资料修改不影响课程，前端资料页没有加载链 |
| PDF 未发布成 HTTP 资源 | app 无 StaticFiles/下载接口；前端直接用相对路径 | 浏览器无法据磁盘路径读取上传文件 |
| 无章节到 PDF 页码映射 | MarkdownSection、pdfStore、LectureSection | 点击标题只打开面板；没有“对应页”定位 |
| 未配置 PDF worker | PDFViewer.tsx；无 pdfjs workerSrc 设置 | PDF 渲染配置需要运行验证 |
| 历史 PDF ID 错误 | frontend lectureService 读取 result.pdf_id | SSE 响应只有 id，新增 PDF 历史 ID 为 undefined |
| 历史恢复不完整 | LecturePage.tsx | PDF/聊天/章节可能继续展示上一课数据 |
| 导入大小写不一致 | 实际 lectureInput.tsx，导入 LectureInput | 在区分大小写的系统上无法解析模块 |
| 旧布局类型不匹配 | MainLayout 无 props 使用 ChatWindow | 即使未渲染，也位于 TS 编译范围，可能导致构建错误 |
| TS 类型用法待修 | MarkdownSection 使用全局 JSX、普通导入 ReactNode | 与 React 19 类型/编译配置兼容性需构建确认 |
| 初次设置读取会覆盖为空 | frontend/api/settings.ts | success:false 时仍返回含 undefined 的设置对象 |
| 失败课程/文件未清理 | lecture_service 多次提交、except 无完整回滚/清理 | 历史可能存在未完成课程，文件与记录状态不一致 |
| 全局模型可被并发覆盖 | ModelManager.configure | 不同课程请求之间缺少模型隔离 |
| SSE 只支持单进程内存队列 | ProgressStore | 重启丢进度；多 worker 可能找不到 task；非广播流，不能可靠重连/多订阅 |
| 任务与队列缺乏生命周期保障 | create_task、ProgressStore | 无持久任务、超时、取消或断线重放；无消费者时队列可能不清理 |
| 错误反馈容易消失 | LectureProgress 仅 loading 时显示，finally 关闭 loading | error 保存到 store 后进度组件随即隐藏，用户多看到通用 alert |

另有当前范围限制：历史没有分页、删除/重命名接口；文件上传未限制大小与内容；CORS 开放所有来源并允许 credentials；数据库密钥、localStorage 密钥和调试日志均未脱敏；SQLite connect_args 固定 check_same_thread=False，更换数据库引擎需检查兼容性。这里记录的是实际代码现状，不表示本次已经新增安全或部署要求。

## 10. 后续修改时的定位索引

| 后续需求 | 首先查看的位置 |
| --- | --- |
| 改课程内容/中文教学风格 | backend/tasks/lecturer_task.py、prompts/lecturer/* |
| 改大纲步骤/进度文案 | lecture_crew.py、lecture_service.STEP_LABELS、LectureProgress、lectureStore |
| 改模型来源或参数 | config.py、model_manager.py、Home.tsx、settingsStore、settings API |
| 改上传/下载/PDF 展示 | lecture_service.py、app.py、PDFViewer、pdfStore、Vite/Axios 地址 |
| 完成章节问答 | CrewManager、chat_service.py、ChatHistory、api/chat、chatService |
| 完成练习闭环 | practice_service、practice_crew、3 个练习 Task、Practice/PracticeQuestion、PracticePage/practiceStore |
| 统一资料与画像 | profile API、ProfileService、StudentProfileTask、ProfilePage/profileStore |
| 修历史恢复 | lecture detail API、LecturePage、historyStore、pdfStore、chatStore |
| 改数据库字段 | database/models.py、请求/响应 DTO、前端 DTO；同时处理已有数据库迁移 |
| 改布局/样式 | LecturePage、组件和 styles/globals.css 的导入级联 |
| 做运行验证 | 先处理建表与导入/类型问题，再 build/lint；最后接模型验证完整业务 |

本文建立后续工作的源码基线；功能调整后，尤其是字段、API 和 AI 输出结构变化时，应同步更新对应章节。
