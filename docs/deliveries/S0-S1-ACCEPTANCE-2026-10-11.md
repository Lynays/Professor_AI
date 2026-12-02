# S0 / S1 验收与补充修复

日期：2026-10-11（Asia/Tokyo）。状态：**已完成验收与补充修复；有保留通过，不等于全套门禁通过。**

## 范围及基线

用户指向的 `doc/evidence/S0-2026-10` 实际位于工作树 `/Users/wanghaoxuan/.codex/worktrees/6b9c/ProfessorAI/docs/evidence/S0-2026-10-10/`。同时读取了该树的 S0、S1 交付文件及实现，因为 S0 的完成说明引用 S1 测试和迁移。

依据为原施工规范 `docs/AI_IMPLEMENTATION_STANDARD_2026-10-10.md`（位于 8274 工作树），以及本次用户“测试一下，有 bug 修一修”的指示。

被验收分支：`codex/s1-compatibility-fixes`；HEAD：`7f33febe76d6375a4c8fa72d3e0f6502990a2c9c`。原 S0/S1 代码已处于未提交状态。本轮不提交、不推送、不合并 main，不覆盖原有交付 MD，不修改冻结哈希或 Skill。

## 验收结论

|项目|结论|依据/保留项|
|---|---|---|
|分支与范围控制|通过|施工位于独立分支；没有新增 v2 接口、变更教学规则或凭据 API|
|S0 基线可复核性|本轮已补充复核|隔离复跑得到后端106通过/3失败、前端原有29通过，与交付一致；原始运行日志新增归档|
|S0 测试先行|保留流程偏差|原施工未完整保留事前红灯证据；事后复现不能补成“先测试后修复”。本轮新增4个问题保留红灯及绿灯日志|
|S0 迁移范围|任务日志范围通过|检查及既有测试覆盖空/旧任务库、重复迁移、中断回滚、checksum拒绝；业务数据库通用迁移仍未实现，不能宣称整个项目迁移体系完成|
|S1 B01/B06/B07|本次自动测试通过|Markdown结构、初始标题、任务TTL清理/迁移用例通过；未执行真实模型或用户数据库迁移|
|S1 B03/B04/B05|补充修复后通过本次用例|原测试遗漏了恢复竞态；本次发现并修复4项问题，增加7项回归|
|B08冻结检查|待批准，门禁仍失败|3个测试继续失败；不自动登记例外，不取消保护|
|真实教学质量/浏览器人工验收|未覆盖|本轮是隔离自动测试及代码验收，不宣称真实模型、真实浏览器与公网部署已验收|

可以继续在该分支本地测试；不能依据本次结果宣称“后端全绿”或“完整 S0 的所有标准无偏差达成”。B02 安全整改仍属后续范围，对外部署前必须单独完成。

## 本轮发现并修复的问题

四个问题均位于 `frontend/src/services/lectureService.ts`，先用正确行为断言复现为4失败，再修改实现。

### A01：恢复完成任务时，同一课程仍显示生成中

触发：刷新恢复任务时，历史已选中该课程，阅读区载入的是 generating/空正文版本。原代码仅在未选任何课程时应用完成详情，导致同一课程停留在旧状态。

修复：已完成课程与当前选中 ID 一致时也刷新阅读区；异步读取返回后再核对当前选择。若用户切到另一课程，不抢占阅读。覆盖启动时已完成，以及订阅过程中完成两条路径。

### A02：已失败任务被再次订阅

触发：恢复任务后，经状态核对确认 failed，watcher 拒绝 Promise；外层通用 catch 把业务失败误当网络失败，重新创建 watcher。

修复：watcher 已处理终态错误后在恢复分支消化该拒绝，不再进入传输错误的重新订阅路径。失败状态保留供界面展示。

### A03：迟到的状态查询把完成任务改回 running

触发：状态查询在途时任务已完成，随后旧查询返回 running；原代码未检查 watcher 是否终止，重新激活任务。

修复：查询成功与失败返回后都检查 active，终态清理后忽略迟到响应；404 等迟到错误也不得覆盖成功状态。

### A04：联网事件引发重复状态查询/连接

触发：正在查询任务状态时，多次 online 通知重复进入 syncStatus，产生并行查询，返回后可能重复连接。

修复：同一 watcher 只允许一个在途状态查询；合并重连意图，查询结束按当前网络状态处理。离线不创建 EventSource；换连接前关闭旧订阅。所有终态清理 timer/listener。

## 文件、接口与数据

本轮仅修改一份业务源码：`frontend/src/services/lectureService.ts`。

新增：`frontend/src/test/taskLifecycle.test.ts`，包含以下7项测试：

1. 已完成任务刷新当前同一课程。
2. 恢复中的任务失败后不重新订阅。
3. 迟到运行状态不重新激活终态任务。
4. 多次联网通知共用一次在途查询。
5. 恢复期间切换别的课程不抢占阅读。
6. 离线不建流，联网后只建一个连接。
7. 迟到的查询错误不覆盖完成状态。

本轮没有 API、请求/响应字段、数据库、模板、评分、MD冻结规则或主题样式变化，不需要新增数据迁移。原 S1 任务日志迁移保留不动。

## 验证与证据

证据目录：[`../evidence/acceptance-2026-10-11/`](../evidence/acceptance-2026-10-11/)。

|检查|结果|证据|
|---|---|---|
|后端完整套件|106 passed、3 failed、23 warnings|backend-tests.txt|
|修复前前端原套件|29 passed|frontend-tests.txt|
|新增4项边界复现|4 failed，确认原实现有问题|task-boundary-red.txt|
|4项修复回归|4 passed|task-boundary-green.txt|
|最终前端完整套件|36 passed，5 files|frontend-final.txt|
|ESLint|通过|frontend-lint.txt|
|TypeScript + Vite build|通过|frontend-build.txt|

后端失败仅为以下现有测试，未因本轮前端修改引入后端差异：

- `test_adaptive_teaching.py::test_all_existing_markdown_remains_unchanged`
- `test_agent_skills.py::test_all_preexisting_markdown_documents_remain_unchanged`
- `test_teaching_templates.py::test_all_preexisting_markdown_frozen`

测试在 `/private/tmp/professorai-acceptance-eu_mmng8/repo` 隔离副本运行，模型均使用 fake/test key；数据库与存储、CrewAI目录均指向临时目录，关闭遥测。没有复制真实 `.env`，未启动/停止用户服务，未调用真实模型。

执行命令主体：

```bash
# 后端：cwd 为临时验收目录，并配置隔离环境变量
/Users/wanghaoxuan/.codex/worktrees/8274/ProfessorAI/.venv/bin/python -m pytest /private/tmp/professorai-acceptance-eu_mmng8/repo/tests -q
# 前端：cwd 为临时副本的 frontend
npm test -- --run src/test/taskLifecycle.test.ts
npm test -- --run
npm run lint
npm run build -- --outDir /private/tmp/professorai-acceptance-eu_mmng8/dist
```

后端环境变量包括 `PYTHONPATH` 指向隔离 repo，`DATABASE_URL` 和 STORAGE/UPLOAD/MARKDOWN/VECTOR/PROFILE/CREWAI_STORAGE_DIR 指向临时 runtime 子目录；`OPENROUTER_API_KEY`/`OPENAI_API_KEY` 使用 `sk-test-only`；`OTEL_SDK_DISABLED=true`、`DO_NOT_TRACK=1`。不能省略隔离配置后在真实应用目录直接运行这些验证命令。

前端复用现有安装包的符号链接 overlay；Vite临时缓存和构建产物在隔离目录。回写前核对原源码 Git blob 为 `0cbcaf7910ca59b17438ba6df98ee70a886b6236`，并检查受测代码与目标源码的差异仅为本轮待回写修复，避免覆盖并发修改。`tested-source-sha256.json` 记录受测源码内容摘要。

## 使用与回退

本次修复位置仍为 `/Users/wanghaoxuan/.codex/worktrees/6b9c/ProfessorAI`，不是 8274 文档工作树，也不在 main。使用该目录原有启动流程即可；本轮没有运行中的预览地址或新端口，不能去 GitHub 查找未推送内容。

代码回退：证据中的 `acceptance-fix.patch` 只包含本轮服务修复与新增测试，可在确认文件未有后续修改后先执行 `git apply --reverse --check`，再反向应用。不要 `git checkout` 整个文件，否则会同时抹掉原 S1 未提交施工。数据无需回退；没有对用户库执行迁移。原施工的迁移回退仍按 S1 文档处理。

本轮交付文件只新增，不改原 S0/S1 结论，以免把后续验收结果伪写成原施工已经完成的证据。
