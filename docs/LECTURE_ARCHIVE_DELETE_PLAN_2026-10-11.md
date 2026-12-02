# 课程会话归档与删除施工方案

日期：2026-10-11。状态：**待确认的功能设计，尚未实现**。

实现基线：`codex/s1-compatibility-fixes`，工作树 `/Users/wanghaoxuan/.codex/worktrees/6b9c/ProfessorAI`，HEAD `7f33febe76d6375a4c8fa72d3e0f6502990a2c9c`，包含尚未提交的 S0/S1 施工与验收修复。实际施工前重新核对差异，不能仅按 HEAD 判断代码版本。

本次只新增方案文档，不修改现有源码、API、既有 MD 或用户数据。方案确认后再实施；不在 main 上施工。

## 1. 现状与目标

左侧学习记录的每个项目是一个 Lecture，不是单条 ChatHistory。操作对象称“课程会话”，包括讲义及其关联问答、练习和教材引用。本轮不提供单条问答删除。

现有实现：

- `LectureItem.tsx` 整行是一个选择按钮，没有操作菜单。
- `/api/history/lectures` 与 `/api/history/pdfs` 返回全部课程相关记录，后端没有归档/删除能力。
- `historyStore.removeLecture` 仅从内存数组移除，刷新会回来；`setLectures` 使用合并旧列表的逻辑，服务端消失的记录也可能重新出现。
- Lecture.status 表示生成状态，不能复用它表达归档或删除。
- 聊天、练习等部分关联只有 lecture_id，没有数据库级级联删除配置；直接删除 Lecture 行会留下孤立记录或破坏文件关联。

目标：用户可以归档、不归档、删除和恢复课程会话，刷新后状态保持；生成进度和其他课程不受影响；兼容现有经典/书香木纹两种主题。

## 2. 产品规则与首版范围

### 2.1 建议采用的语义

|动作|用户结果|数据处理|
|---|---|---|
|归档|从默认学习记录移到“已归档”|保留讲义、问答、练习、PDF；仍能打开和继续学习|
|取消归档|回到默认学习记录|不重新生成，不创建新 ID|
|删除|从学习记录/已归档移到“回收站”|软删除；普通详情、问答、练习及教材访问被阻止|
|恢复|从回收站回到删除前分类|原本归档则恢复到已归档，否则回学习记录；ID及记录不变|

**首版不做永久删除、不自动清空回收站、不释放文件空间、不做批量操作。** 回收站明确显示“课程可恢复，文件仍保留；本操作不会释放磁盘空间”。若以后需要不可恢复删除，应另设计文件引用计数、关联数据清理、备份和确认流程。

归档是整理，不是只读锁；归档课程继续问答不会自动取消归档。软删除不是个人数据彻底擦除；既有全局学习画像不会自动撤销已吸收的知识状态，界面删除说明必须明确这一点。

### 2.2 不允许执行的情况

以下情况归档/删除返回409，不自动取消后台工作：

- Lecture.status=generating。
- 存在同课程 queued/running GenerationTask。
- 同课程练习处于 grading。

UI 禁用相应菜单并提示“课程正在生成/练习正在批改，完成后再操作”。后端仍独立校验，不能依赖前端禁用。失败课程可以整理；没有取消功能时不在此阶段顺便实现任务取消。

问答、练习生成及画像模型调用期间可能发生删除：由提交前的课程可见性检查阻止迟到写入，不长时间锁数据库或等模型返回才能删除。归档不阻止这些操作。

## 3. 前端交互

### 3.1 侧边栏结构

在“学习记录”区域增加三种视图：学习记录、已归档、回收站。默认学习记录；页签/入口清晰，不为每一项额外展示复杂字段。

每行右侧增加“更多”按钮：

- 学习记录：归档、删除。
- 已归档：取消归档、删除。
- 回收站：恢复；行本身不打开讲义，只展示标题、原分类和删除时间。

桌面 hover/focus 可加强显示操作按钮；触屏始终可见。收起侧边栏时保留带 aria-label 的操作入口或可访问弹出菜单，不把操作完全依赖右键。使用行容器包裹两个并列按钮，**禁止 button 嵌套 button**。更多按钮不能触发行选择。

菜单支持键盘打开、方向键切换、Escape关闭、点击外部关闭、关闭后焦点返回触发按钮。弹出层不能被侧边栏 overflow 裁切。危险操作使用主题内已有错误色，不新增一套视觉风格。

### 3.2 确认和反馈

归档/取消归档无需弹窗，成功提示“已归档，可在已归档中查看”或“已移回学习记录”。删除弹窗包含课程标题、移入回收站可恢复、教材等仍保留、既有学习画像不自动回退的说明；按钮为“取消”“移入回收站”，不含糊写“确定”。

采用服务端成功后更新列表的策略：请求中只禁用该行操作；请求失败保留原课程、选择和输入，显示错误及重试。首版不强制做定时消失的“撤销”功能，恢复入口是回收站。

归档当前课程：阅读区继续展示，显示已归档标识，不强制跳页。删除当前课程：成功后取消其读取、清空当前讲义/聊天/PDF及选择，回到新课空态；不擅自选下一门课。删除非当前课程不影响阅读。

“我的教材”默认只展示未归档、未删除课程的教材。已归档课程可从其详情打开 PDF；删除课程的教材入口隐藏。首版不对教材独立归档/删除。

## 4. 数据模型与迁移

给业务库 lectures 增加字段：

|字段|数据库类型/默认|规则|
|---|---|---|
|archived_at|DATETIME，可空，默认NULL|归档时间；取消归档清空；删除时保留，供恢复原分类|
|deleted_at|DATETIME，可空，默认NULL|移入回收站时间；恢复清空|
|lifecycle_revision|INTEGER NOT NULL DEFAULT 0|状态变更版本；每次真实变更+1，用于并发控制|

逻辑状态由时间字段派生：deleted_at非空→trashed；否则archived_at非空→archived；其余active。**不再额外存一个可能失配的 lifecycle 枚举列**。API 可返回派生 lifecycle。

Lecture.status、created_at、原ID、文件路径、模板快照、章节、聊天和练习均不改变。时间写UTC，新接口以RFC3339返回。默认历史接口保留旧时间字符串格式。

索引建议 `(deleted_at, archived_at, created_at, id)`；归档/回收站排序可按实际查询计划补索引，不能无理由堆叠。

### 4.1 迁移实现要求

现有业务库 `init_db.py` 仅做简单补列；S1 的版本迁移位于独立任务日志库，不能误把业务表迁移写入 `backend/runtime/migrations`。

新增业务库迁移入口，例如 `backend/database/migrations/001_lecture_lifecycle.sql`，以及业务库自己的 schema_migrations(version,checksum,applied_at)。先识别当前旧库结构，再顺序执行；旧数据三列分别为NULL/NULL/0，因此都仍在学习记录。

空库与已有库采用同一个最终schema；避免 ORM create_all 已建新列后又执行同名 ALTER。可以在受控迁移器中按列是否存在执行升级，并对最终列类型、默认值及索引校验；不能只遇到“列已存在”就吞掉所有异常。新库建成后在同一事务登记该基线，旧库升级后登记同一版本。

迁移前使用 SQLite 一致性备份，验证空库、旧库、重复执行、中断回滚、checksum不符拒绝。业务库多出迁移记录表后，既有“恰好9张表”测试应改为精确验证9张业务表及显式允许的迁移表，不删除业务表保护。

回退提示：旧版代码不认识 deleted_at，回退旧代码后可能重新显示已删除课程。回退必须协调数据备份或保留过滤兼容层，不能声称“附加列可忽略，所以没有用户可见影响”。

## 5. API 契约（拟新增）

所有请求使用现有 `/api` 前缀；新增服务端模型及前端类型集中定义，避免散落字典。

### 5.1 列表

`GET /api/lecture-library?view=active&limit=30&cursor=...`

view：active / archived / trash，默认active；limit 1～100，默认30。返回：

```json
{
  "items": [
    {
      "id": 18,
      "title": "SQL 入门",
      "status": "completed",
      "lifecycle": "active",
      "created_at": "2026-10-11T02:00:00Z",
      "archived_at": null,
      "deleted_at": null,
      "lifecycle_revision": 0,
      "allowed_actions": ["archive", "trash"],
      "blocked_reason": null
    }
  ],
  "next_cursor": null,
  "counts": {"active": 12, "archived": 3, "trash": 1}
}
```

active按created_at/id倒序，archived按archived_at/id倒序，trash按deleted_at/id倒序。cursor是不透明、可验证的游标，绑定view和排序边界；无效游标422。计数表示数据库中该分类总数，不是当前页条数。列表项与counts使用一致读事务，不承诺跨多页长期快照。

allowed_actions由服务端结合生成/批改状态推导；UI可禁用并提示，但提交仍重新判断。trash只有restore。未找到的课程不应被任务历史“自动补回”列表。

### 5.2 生命周期操作

`PATCH /api/lecture/{lecture_id}/lifecycle`

```json
{
  "action": "archive",
  "expected_revision": 0
}
```

- action：archive / unarchive / trash / restore。
- expected_revision：整数>=0，必填；禁止客户端提交时间或直接写字段。
- 成功200，返回 `{ "success": true, "lecture": <与列表单项一致> }`。
- 不存在404；状态/版本冲突409；输入错误422。
- 新接口错误沿用现有FastAPI的detail外层，detail对象包含code、message；不改旧接口错误格式。

```json
{
  "detail": {
    "code": "LECTURE_REVISION_CONFLICT",
    "message": "该课程已在其他页面更新，请刷新后重试"
  }
}
```

错误code至少：LECTURE_BUSY、LECTURE_REVISION_CONFLICT、LECTURE_ACTION_INVALID。

### 5.3 状态转换

|当前|动作|结果|
|---|---|---|
|active|archive|设置archived_at，revision+1|
|archived|unarchive|清空archived_at，revision+1|
|active/archived|trash|设置deleted_at，保留archived_at，revision+1|
|trash|restore|清空deleted_at，保留archived_at，revision+1|

同态archive(active以外的archived)、unarchive(active)、trash(trash)、restore(非trash)可在版本匹配时返回200且不增加revision；其他不合法跨状态动作409，例如对trash执行archive。

先验证expected_revision，再判断是否无需改变。网络重试收到409时客户端重新读取并确认目标状态，不盲增revision重发。并发操作用条件UPDATE和受影响行数确认，禁止“先查然后无条件覆盖”。

### 5.4 现有接口的明确行为变更

路径和响应字段不删除，但需要同步更新测试及发布说明：

- `/history/lectures`、`/history/pdfs` 默认仅返回active，避免旧页面把归档/删除课程放回侧边栏；这是筛选语义变更，不能宣称接口行为完全不变。
- 归档课程的详情、PDF、问答和练习保持可用。
- deleted课程的普通详情/PDF返回404；聊天、练习生成/提交也按所属课程拒绝。仅管理列表暴露回收站必要元数据，不返回正文、答案或真实文件路径。
- 现有task状态/SSE接口在返回课程结果前检查所属课程是否deleted；已删除课程不重放result正文，返回既有错误结构并结束。归档课程的任务读取不受影响。

OpenAPI和前端API源码的冻结测试会受新增接口影响，必须按本功能批准的精确契约更新测试基线并保留历史证据；不顺便解决未批准的 B08 MD 哈希例外，不“全部重录基线”。

## 6. 后端实现与竞态

新增 `LectureLifecycleService` 与统一 `get_accessible_lecture` / 查询过滤函数。路由只验证请求、调用Service并映射响应，不重复写归档条件。

操作事务：读取课程和revision→检查活动任务/批改→验证动作→条件更新→提交→返回最新管理项。SQLite中需要将忙碌状态检查与写入纳入同一短写事务；练习grading认领同样先在短事务验证deleted_at。不得在模型请求期间持有数据库写锁。

所有会写回课程相关内容的模型操作采用两阶段：

1. 调用模型前读取未删除课程及输入，结束读取事务。
2. 模型完成后开启新事务，重新查询deleted_at，再写聊天/练习/画像。不能只检查SQLAlchemy identity map中的旧Lecture对象。

删除和写回必须使用相同事务串行策略：删除先提交则迟到写回拒绝；写回先提交则其数据随课程一起进入回收站。迟到生成内容不能创建新的可见课程。画像任务删除后不再写入；此前已保存全局画像不自动回滚。

覆盖入口：`api/lecture.py`、`api/history.py`、`services/chat_service.py`、`practice_service.py`、`profile_service.py`、`lecture_service.py` 的恢复/最终提交以及任务结果读取。练习提交首先由practice_id反查lecture并校验，包括“已提交直接返回成绩”的路径，避免绕过删除判断。

归档/删除不移除PDF和Markdown文件；不触发TaskStore.prune，也不修改任务TTL。回收站恢复只更新生命周期，不能将原failed课程重标为completed或重新执行模型。

本项目当前仍是单用户模式；不靠新字段虚构身份隔离。后续多用户上线须将全部管理、详情和文件接口纳入统一owner校验。

## 7. 前端状态同步

新增 `lectureLibraryStore`（或明确拆分现有historyStore）维护三类分页列表、counts、loading/error及每行mutationPending。生命周期事实以服务端为准，不只存在sessionStorage。

禁止继续用当前“缺失项保留旧数组”的merge作为权威列表更新：首屏刷新替换该view；加载下一页仅按ID去重追加；归档/删除成功后更新实体、从旧分类移除、使目标分类缓存失效。分页计数来自服务端重新核对。

每个列表请求捕获requestVersion；mutation开始时提升对应视图版本，成功/失败后重新拉取必要列表。老请求迟到时丢弃，不能把刚删除项目复活。并发用户操作按lecture_id串行，不全局禁用其他课程。

现有任务完成回调调用addResultToHistory：应改为使管理列表失效并按服务端分类刷新，不能不检查生命周期直接prepend。归档的完成记录不得插回active。

删除当前课成功后：

- 递增阅读请求revision并AbortController取消读取；增加明确 `clearSelection()`，不要通过伪造ID清空。
- 清理当前讲义、聊天、PDF、该课程练习会话及选中章节；不清其他课程草稿。
- 新增 `PracticeStore.clearLecture(lectureId)` 等有界方法，拒绝旧响应写回该已删除课程；恢复时重新从服务端读取。
- 任务store只清理该课程终态展示，不清其他正在生成任务；不清composer的新课输入草稿。
- 浏览器其他标签页可用BroadcastChannel发送“课程列表失效”消息，收到后重新查询服务端；不把广播数据视为授权状态。window focus时也重新验证列表和当前课程，作为不支持广播的降级。

404处理：当前课程若已被其他页面删除，退出旧阅读并提示“课程已移入回收站或不可用”；网络错误不得误判为删除。

## 8. 文件施工清单

|模块|实际或拟新增位置|
|---|---|
|行菜单与分类视图|`frontend/src/components/sidebar/LectureItem.tsx`、`Sidebar.tsx`|
|确认对话框|新增 `frontend/src/components/lecture/DeleteLectureDialog.tsx`|
|管理接口与类型|新增 `frontend/src/api/lectureLibrary.ts`|
|状态/操作协调|新增library store/service；调整historyStore、lectureService、chatService、practiceStore|
|视觉兼容|沿用refinements/appearance变量，小范围增加菜单和dialog样式|
|后端请求/响应|`backend/models/request_models.py`、`response_models.py`|
|管理路由|新增 `backend/api/lecture_library.py` 并注册；生命周期路由按明确前缀注册|
|业务Service|新增 `backend/services/lecture_lifecycle_service.py` 和共用可见性检查|
|持久化|`backend/database/models.py`、`init_db.py`、业务库迁移目录|
|关联保护|lecture/history/chat/practice/profile各入口|
|测试|新增 `tests/test_lecture_lifecycle.py`、前端 `lectureLibrary.test.tsx`|

不修改既有提示词或Skills，不重构模型Runtime，不重新设计生成工作流。

## 9. 分步实施与验收

### L1：数据与后端契约

实现迁移、生命周期服务、列表和操作路由、旧入口过滤、忙碌与迟到写保护。先用临时数据库验证状态机及关联访问，再接前端。

必测：空/旧库迁移、重复执行、checksum；旧课默认active；归档/取消归档；active和archived分别删除后恢复原分类；非法动作；重复请求；revision冲突；生成中/批改中拒绝；不存在404；没有真实文件删除。

### L2：侧边栏与状态协调

实现菜单、分类、回收站、确认与错误状态；修正列表merge和旧请求回写；当前阅读/其他课程/练习/PDF状态正确联动。

必测：菜单不选课；点击取消无请求；失败保留列表；成功刷新不复活；归档当前课继续阅读；删除当前课清空；删除其他课不抢阅读；归档PDF仍可打开；删除PDF不可访问；跨标签页失效与focus恢复。

### L3：回归与交付

复跑已有任务恢复7项、前端全套、lint/build及后端全套；保留B08原有失败的准确报告。测试包含迟到列表、迟到聊天/练习/画像写入、终态SSE重放及任务完成后分类不回跳。AI均用fake，不消费模型额度。

人工检查两主题、桌面/窄屏、键盘菜单和弹窗、滚动裁切、空分类，以及刷新后的恢复行为。没有实际做过的浏览器检查不得填通过。

新增交付 `docs/deliveries/LECTURE_LIFECYCLE-日期.md`，证据 `docs/evidence/lecture-lifecycle-日期/`，记录分支/HEAD、未提交状态、API差异、迁移版本、测试命令与结果、截图、回退办法和限制。不得只写“已完成”而无测试证据。

## 10. 方案确认点

建议按本方案实施的首版为：**归档可继续学习；删除进入可恢复回收站；不永久删除文件；忙碌课程暂不允许整理。**

用户确认方案后，授权范围包含本文列出的新增接口、旧历史筛选语义、业务库附加字段和对应契约测试更新；不包含修改既有MD、B08冻结例外、永久删除、多用户认证、部署或合并main。
