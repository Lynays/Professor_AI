# 课程会话归档与删除交付

日期：2026-10-11。L1、L2、L3 已完成，交付为本地未提交修改。后端全量仍有施工前已存在的 3 项 B08 文档冻结失败，不能称为全套绿色。

## 施工依据与工作树

依据 `docs/LECTURE_ARCHIVE_DELETE_PLAN_2026-10-11.md`，按 L1→L2→L3 执行。用户明确批准该方案中的接口扩展、历史筛选语义和业务库迁移；没有扩大到 B08、永久删除、取消任务、部署或合并 main。

- 工作树：`/Users/wanghaoxuan/.codex/worktrees/6b9c/ProfessorAI`。
- 分支：`codex/s1-compatibility-fixes`。
- 起始及结束 HEAD：`7f33febe76d6375a4c8fa72d3e0f6502990a2c9c`，没有提交、推送或修改 main。
- main 在交付时指向 `166412956594a44abe3e3f0382fac9ba461ce917`。
- 施工前记录了状态、42 个已有改动/证据文件的哈希及源码备份。结束审计：34 个文件字节不变，8 个文件在既有改动上增加本功能；没有丢失文件，没有修改既有 MD、Skill 或历史基线。
- 原源码备份：`/private/tmp/professorai-lifecycle-start-_veylgmh`。保留先前 S0/S1 文档和验收证据。

证据根目录：`/Users/wanghaoxuan/.codex/worktrees/6b9c/ProfessorAI/docs/evidence/lecture-lifecycle-2026-10-11/`。其中 `starting-state.json`、`starting-changes.patch` 和 `preservation-audit.json` 分别记录施工前状态、先前未提交差异和结束保留审计。

本次 PR 中的 `starting-changes.patch` 仅收录该历史补丁中与本次提交范围相符的文件。

## 用户可见行为

侧栏支持学习记录、已归档和回收站；各行提供独立的更多按钮、键盘菜单和请求反馈。归档课程继续阅读、打开教材、问答与练习；当前阅读显示归档标识。取消归档返回学习记录。

删除须确认课程标题，并说明可以恢复、文件保留、不释放磁盘空间及全局学习画像不自动回退。成功后进入回收站；普通详情、教材、问答、练习及任务结果访问被阻止。恢复保留原 ID、内容、生成状态及删除前的归档分类。

删除当前课程会取消读取，清空其正文、聊天、PDF、章节选择、练习和终态任务展示；保持其他课程、运行中任务及新课草稿，不自动选择下一门课。失败时保留阅读、列表与输入。其他标签页广播只发失效通知，状态重新查询服务器；窗口 focus 同样重验证，网络失败不当作删除。

生成中、存在 queued/running 任务或练习 grading 的课程不能整理，服务端返回 409，不取消后台工作。迟到的聊天、练习、画像与讲义提交均重新校验可见性，模型调用期间不持有写锁。

## 实际实现映射

|位置|职责|
|---|---|
|`backend/database/models.py`、`init_db.py`、`migration_runner.py`、`migrations/001_lecture_lifecycle.sql`|业务库字段、事务迁移、备份、checksum 和最终 schema 校验|
|`backend/services/lecture_access.py`、`lecture_lifecycle_service.py`|共用可见性、短写事务、分类计数、游标和 CAS 状态转换|
|`backend/api/lecture_library.py`、`backend/models/request_models.py`、`response_models.py`、`backend/app.py`|新增管理路由及集中契约|
|`backend/api/history.py`、`lecture.py`|active 历史筛选、详情/PDF/任务/SSE 保护|
|`backend/services/chat_service.py`、`practice_service.py`、`profile_service.py`、`lecture_service.py`|模型前结束读事务、写回前刷新可见性、评分认领及恢复保护|
|`frontend/src/api/lectureLibrary.ts`、`store/lectureLibraryStore.ts`、`services/lectureLibraryService.ts`|分类分页、计数、请求版本、行操作、错误和跨页同步|
|`frontend/src/components/sidebar/Sidebar.tsx`、`LectureItem.tsx`、`components/lecture/DeleteLectureDialog.tsx`|菜单、分类、回收站和确认；菜单/对话框使用 portal|
|`frontend/src/services/lectureService.ts`、`chatService.ts`、`store/historyStore.ts`、`practiceStore.ts`|权威替换、有界清理、拒绝迟到响应；资源 404 再核实课程详情|
|`frontend/src/App.tsx`、`pages/LecturePage.tsx`、`components/lecture/LectureProgress.tsx`、`styles/lecture-library.css`、`globals.css`|初始化/focus 同步、归档标识、独立读取错误和两主题视觉兼容|
|`tests/test_lecture_lifecycle.py`、`frontend/src/test/lectureLibrary.test.tsx`|22 个后端生命周期测试及 13 个前端生命周期测试|
|`tests/test_phase1.py`、`test_agent_skills.py`|显式保护原 9 个业务表及迁移表；历史契约加精确扩展|

`lifecycle-source-files.json` 列出本轮 37 个源码/测试文件。`lifecycle-only.patch` 对比施工前工作内容，不混入先前 S1 差异；已执行逆向 `--check` 验证可回到施工前源码，未实际回退。

## API 与兼容

新增 `GET /api/lecture-library`，参数为 view=active/archived/trash、limit=1..100（默认30）和可选 cursor。返回 items、next_cursor、三个分类总数；条目与计数使用显式同一 SQLite 读快照，分页追加按时间与 ID 倒序。游标签名校验并绑定分类。

新增 `PATCH /api/lecture/{lecture_id}/lifecycle`，只接受 action=archive/unarchive/trash/restore 和严格非负整数 expected_revision。成功返回 success 和管理条目。真实变更 revision+1；匹配版本的同态操作不增加版本；先检查 revision，再判断同态。不存在 404、冲突/忙碌/非法状态 409、输入或无效游标 422。新增业务错误 detail 含 code、message；输入校验保留 FastAPI 的 422 结构。

管理条目集中定义 lifecycle、UTC RFC3339 时间、lifecycle_revision、allowed_actions 和 blocked_reason；回收站不暴露正文、答案或文件路径。生成状态仍使用 Lecture.status，与生命周期分离。

旧历史接口 `/api/history/lectures` 和 `/api/history/pdfs` **改为仅 active**；这是明确的筛选语义变化。旧详情字段、旧时间格式及旧错误形状保持。归档可访问；已删除返回 404。SSE 在重放结果前检查课程，已删除时发送原有 error 事件并结束，不返回 result 正文。

历史 OpenAPI、前端 API 源码哈希基线未重录。`openapi-extension.json` 只新增 2 条路径、5 个模型；`frontend-api-extension.json` 只登记 `frontend/src/api/lectureLibrary.ts`。契约测试将历史基线与这些精确扩展合并后逐项比较；其他旧 API 文件哈希保持。没有更改 B08 冻结规则。

## 迁移与数据

业务迁移版本：001；SQL SHA256：`fad5db83e2b7a74d6267338c46d4acc1a39619615a088d3eded5c156db7aebaa`。

增加 nullable DATETIME archived_at/deleted_at，INTEGER NOT NULL DEFAULT 0 lifecycle_revision，索引 `(deleted_at, archived_at, created_at, id)`，及独立 schema_migrations。旧记录回填 NULL/NULL/0，保持 active；不删除或改写原 ID、状态、关联数据与文件。任务日志库迁移、TTL 和清理机制保持既有 S1 实现。

已有业务库升级前通过 SQLite backup API 保存一致性备份（包含已提交 WAL）；目录为数据库文件旁的 `<数据库文件名>.backups`，备份文件权限 0600，目录创建权限 0700。迁移使用 BEGIN IMMEDIATE，异常回滚；新 ORM 空库已存在的三个新列仅在受控条件下跳过 ALTER，最终类型、默认值和索引仍校验。

临时旧库样例验证原记录保持、三列默认值、迁移前备份及重复执行；空库、SQL 中断回滚后重跑、checksum 不符及错误列定义拒绝均通过。本轮没有执行用户业务库升级，没有操作私人讲义或教材；实际生产回填数量为未执行。隔离浏览器库为 37 个合成课程。

## 真实测试证据

以下命令从本工作树执行；验证脚本使用临时数据库/存储、假凭据和 fake 模型，复用已存在的 Python 虚拟环境及前端包，未安装或升级依赖。

|命令（验证脚本均位于证据目录）|结果及证据|
|---|---|
|`python3 docs/evidence/lecture-lifecycle-2026-10-11/run_validation.py backend --label baseline`|106通过、3失败、无跳过，退出1；`backend-baseline.log`|
|`python3 docs/evidence/lecture-lifecycle-2026-10-11/run_validation.py frontend --label baseline`|36通过，lint/build通过，退出0；`frontend-baseline-{1,2,3}.log`|
|`python3 docs/evidence/lecture-lifecycle-2026-10-11/run_validation.py backend tests/test_lecture_lifecycle.py --label L1-red`|旧实现19失败，退出1；`backend-L1-red.log`|
|同上 `--label L1-green`|19通过，退出0；`backend-L1-green.log`|
|`python3 docs/evidence/lecture-lifecycle-2026-10-11/run_validation.py frontend --label L2-red`|新模块尚未存在，新增测试文件导入失败；已有36项通过，构建失败，退出1；原始日志保留|
|`python3 docs/evidence/lecture-lifecycle-2026-10-11/run_validation.py backend tests/test_lecture_lifecycle.py --label L3-worker-green`|22通过、无跳过，退出0；`backend-L3-worker-green.log`|
|`python3 docs/evidence/lecture-lifecycle-2026-10-11/run_validation.py backend --label L3-verified`|128通过、3既有失败、无跳过，退出1；`backend-L3-verified.log`|
|`python3 docs/evidence/lecture-lifecycle-2026-10-11/run_validation.py frontend --label L3-verified`|49通过、无跳过，退出0；`frontend-L3-verified-1.log`|
|同一前端验证命令的 `npm run lint` / `npm run build -- --outDir <临时目录>/dist`|均退出0；`frontend-L3-verified-{2,3}.log`|
|`python3 docs/evidence/lecture-lifecycle-2026-10-11/run_validation.py frontend src/test/taskLifecycle.test.ts --label L3-seven-resume`|已有任务恢复7项逐项通过，退出0；`frontend-L3-seven-resume-1.log`。最终49项全套也包含这7项|
|`git diff --check` / `git apply --reverse --check docs/evidence/lecture-lifecycle-2026-10-11/lifecycle-only.patch`|均退出0，无实际回退|

后端覆盖归档/取消、两种原分类删除恢复、同态/非法状态/输入、版本冲突、并发 CAS、4 种忙碌状态、关联可见性、文件保留、submitted 快捷路径、分页/游标/计数快照、模型期间删除、迟到画像/聊天/练习、grading 认领、终态 SSE、恢复与讲义最终提交保护及迁移异常。

前端覆盖首屏替换/分页去重、旧请求失效、菜单不选课/无嵌套按钮/键盘与外部关闭、确认取消、失败保留/重试、当前与其他课程的有界清理、迟到详情/练习/聊天、focus/广播、归档任务完成不插回 active、初始读取与管理查询的竞态、章节 404 不误删整课。

保留的 B08 失败名称：

1. `test_adaptive_teaching.py::test_all_existing_markdown_remains_unchanged`
2. `test_agent_skills.py::test_all_preexisting_markdown_documents_remain_unchanged`
3. `test_teaching_templates.py::test_all_preexisting_markdown_frozen`

中间失败日志未覆盖：契约扩展前的冻结检查、旧任务测试缺管理 API mock，以及新增 worker 测试最初缺并发槽认领的测试夹具错误，均已修正并复跑。没有删除行为断言或重录历史 MD 清单。`tested-source-sha256.json` 记录最终验证源码。

## 浏览器验收

实际使用 Codex 内置浏览器，桌面1280×720、窄屏390×844，两种主题。页面使用真实后端生命周期接口和构建产物，课程、聊天与 PDF 为合成数据；模型 POST 禁用。测试服务绑定临时随机端口 `127.0.0.1:51202`，现已关闭，并核实进程24839不再存在；测试标签页已关闭、viewport override已恢复，用户既有服务未启动或关闭。

实际通过：行菜单、ArrowDown/Escape 焦点返回、对话框焦点循环及取消、归档当前课保留正文/PDF/问答、删除后清空、刷新仍在回收站、恢复到原分类并打开教材、刷新归档标识、跨标签页取消归档及删除、保留新课主题、37项分页去重、滚动菜单不被 overflow 裁切、桌面/窄屏收起入口、空归档与空回收站。最终控制台 error 记录为空。

浏览器发现“App 初始同步早于懒加载阅读，归档徽标缺失”的竞态，补上读取完成后的重新核对及回归测试，再在同一浏览器刷新验证。`browser-checks.json` 保留修复前失败与修复后通过记录，不隐藏初次结果。

截图包括 `classic-menu-desktop.jpg`、`scholar-delete-dialog-desktop.jpg`、`scholar-trash-desktop.jpg`、`classic-dialog-narrow.jpg`、`scholar-dialog-narrow.jpg`、`classic-collapsed-menu-narrow.jpg`、`scholar-scroll-menu-narrow.jpg`、`scholar-collapsed-menu-desktop.jpg`、两个空分类截图及 `final-scholar-delete-dialog.jpg`。另有 `browser-final-dom.txt` 和 `browser-server.log`。

未验收：真实模型教学质量、私人用户数据库迁移、物理触屏设备和 Safari/Firefox；窄屏检查为浏览器 viewport，不冒充实机触控验收。

## 运行与限制

用户可在本工作树沿用 README 的命令：后端 `python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 8000`；前端在 `frontend` 中执行 `npm run dev`。Vite 配置将 `/api` 代理到127.0.0.1:8000；启动时自动执行业务迁移。当前没有为用户启动8000或前端开发服务，浏览器证据来自已结束的隔离服务。

保持本机单用户、单进程模式。游标签名密钥为进程内随机值，服务重启后旧游标返回422，需刷新分类；不承诺多页长期快照。恢复不会撤销既有全局画像，回收站不释放文件空间。B08仍待单独批准，未新增永久清空、批量、任务取消、认证、模型 runtime 重构或额外部署组件。

## 回退

源码回退需保留先前 S0/S1 未提交工作，不能对整个工作树执行 reset/restore。对本轮专用补丁先执行 `git apply --reverse --check`，确认工作树没有后续改动后，才按需要逆向应用；本轮新增交付/证据独立保留。临时源码备份可辅助逐文件比对，补丁已经过只读逆向校验。

数据回退须先停止相关写入并另外备份当前业务库。SQLite 一致性备份位于数据库旁的 backups 目录；恢复时必须协调业务库及其 WAL/SHM，使用 SQLite 恢复流程，不能在运行时只替换主文件。恢复迁移前备份会丢失备份之后的新学习数据，需先评估和迁出所需记录。本轮没有对用户数据实际执行任何回退。

旧代码不认识 deleted_at，单独回退代码会重新显示已删除课程。因此应保留访问过滤兼容层，或协调数据库快照与用户可见状态后再回退，不能把附加列称为无影响。归档/删除没有移除正式 PDF/Markdown 文件，正常回退不需要恢复文件；不要清空存储目录或任务日志。
