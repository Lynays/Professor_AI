# Part 00 离线回放与审阅

基线为 `main@24dc84a2b1719bfc61d9b9907d12e80ffa114d5a`，候选分支为 `fix/prompt-workflow-00`。本次只新增 [测试模块](../../test_prompt_contracts.py)、[消息探针与合成输入](probe.py)、[v1 检查点](checkpoint-v1.json)、[隔离入口](replay.py) 和本说明。生产逻辑、提示词、模板版本、旧测试和哈希清单均未修改。

## 从仓库根目录复跑

```powershell
.\.venv\Scripts\python.exe -X utf8 tests/fixtures/prompt_workflow/replay.py
.\.venv\Scripts\python.exe -X utf8 tests/fixtures/prompt_workflow/replay.py --group-a
```

每条命令在导入后端前分配独立的系统临时目录，隔离 SQLite、任务、上传、讲义和 CrewAI 存储。入口限制主进程的外部连接和 SQLite 路径，允许 Windows 事件循环使用回环连接。无需启动服务或配置模型。A 组的进程恢复用例沿用已有替身子进程。使用合成 PDF **提取结果**，未读取用户教材或课程库。

| Windows / Python 3.13.13 | 通过 | 严格预期失败 | 失败 | 跳过 |
|---|---:|---:|---:|---:|
| 新增用例 | 13 | 6 | 0 | 0 |
| 既有 A 组，独立运行两次结果一致 | 31 | 0 | 2 | 0 |

- `test_journal_encrypts_credentials_and_preserves_absolute_cursor` 在本机读到文件模式 `0666`，断言要求 `0600`。未验证 Windows ACL。
- `test_all_preexisting_markdown_documents_remain_unchanged` 首处失败为 `backend/prompts/checker/backstory.md`。27 个受检查文件在工作区为 CRLF，Git 基线为 LF。只读比对 Git 对象和内存中还原 LF 的内容，两者均与清单及已有例外规则完全匹配。原始字节断言仍失败。

## 消息和调用序列

`Probe` 替换 Agent 工厂，保存实际角色、目标和背景，在 `_prepare` 返回后的 `kickoff_async` 或 `kickoff` 读取任务正文和 `response_format`。上下文键从正文的 JSON 解码。原始消息仅驻留内存。下表按应用调用计数，不含系统包装或 Token 估算。

| 正常路径 | 无 PDF | 有 PDF | 进度节点 |
|---|---:|---:|---:|
| 自定义 | 5 | 6 | 7 |
| 自适应 v1 | 12 | 13 | 7 |
| 旧关系代数 v1 | 本组未测 | 12 | 7 |

`test_delivery` 的顺序为理解 → 有教材时分析 → 仅自适应规划 → 依赖 → 大纲 → 检查 → 写作。自定义只写一次，两类模板依次写六个单元再走各自终审。跳过分析或大纲修订仍推进对应节点。规划和模板内的多次写作不增加节点。

| 自适应双页样本中每条任务 | 请求 | 第 1 页标记 | 第 2 页单元格 | 画像 |
|---|---:|---:|---:|---:|
| 理解 | 6 | 0 | 0 | 1 |
| 教材分析 | 5 | 1 | 1 | 0 |
| 规划 | 5 | 1 | 1 | 1 |
| 依赖 | 5 | 0 | 0 | 0 |
| 大纲 | 5 | 0 | 0 | 1 |
| 检查 | 5 | 0 | 0 | 0 |
| 各单元写作 | 5 | 1 | 1 | 1 |
| 终审 | 4 | 1 | 1 | 0 |

- 自定义理解含 4 个请求标记，其余各 3 个。双页样本只有分析收到原页和表格。无 PDF 时两种模式的教材标记均为 0。
- `test_outline_repair_and_post_course_skills` 使用另一份单页教材。检查后追加一次修订，共 14 次课程调用，写作收到修订后的大纲。另经同步入口依次调用答疑、出题、评分和画像。
- `test_unit_retry` 让第 2 单元过短，写完即修订一次，共 14 次。另一例让终审给第 2 单元 87 分，追加该单元修订和复审，共 15 次。两次修订均有第 1 单元前文和反馈，缺少第 2 单元原稿。此观察留给 Part 03。
- `test_checkpoint_v1` 从已完成依赖分析的旧状态恢复，仅执行大纲、检查和写作。恢复后状态版本为 2。无修订时仍有 4 个剩余进度节点。`test_fixed_snapshot_resumes_without_rewriting` 从缺少自适应字段的旧模板快照继续，单元 3～6 及终审消息逐条相同，最终正文一致。
- `test_real_executor_receives_prepared_task` 通过真实 CrewAI Agent 和离线 BaseLLM 复核理解需求的角色、目标、背景及任务正文。一次应用调用正常对应一次底层调用。模拟输出格式错误时，框架再调用一次做格式转换，未重新提交原任务。上面三种业务修订则会产生新的应用调用。

## 14 个 Skill

[CONTRACTS 与 check_message](../../test_prompt_contracts.py) 逐项核对资源、上下文键和 Schema。目录名代表 `backend/prompts/<目录>/goal.md` 和 `backstory.md` 按顺序并入背景。空资源用运行时默认背景。目标均取 Skill 的 description。默认角色取 Skill 元数据，只有写作、答疑在课程角色非空时覆盖。表内结构化类型同时出现在任务末尾的 JSON Schema 和 `response_format` 中。写作和答疑的互动规则位于任务末尾，无结构化返回类型。

| Skill | 背景资源 | 输出 |
|---|---|---|
| understand-request | request | TeachingRequest |
| analyze-material | 默认 | MaterialAnalysis |
| plan-teaching-course | 默认 | CoursePlan |
| analyze-dependencies | dependency | Dependencies |
| build-outline | outline | TeachingOutline |
| check-outline | checker | OutlineReview |
| repair-outline | repair | TeachingOutline |
| write-lecture | lecturer，另加 lecture.md | 讲义互动规则 |
| review-teaching-course | 默认 | LectureReview |
| review-lecture | 默认 | LectureReview |
| answer-question | qa | 答疑互动规则 |
| generate-practice | 默认 | GeneratedPractice |
| evaluate-answers | 默认 | Evaluation |
| update-learning-profile | stu | LearningProfile |

## 反例及移交

只有命中已记录行为抛出的 `KnownGap` 可计为 XFAIL。其他异常照常失败。修复满足目标时严格 XPASS 也会使测试失败。对应 Part 应移除该项标记和旧行为分支，保留目标断言，并同步更新受影响的消息基线。

| 用例 | 实测旧行为 | 待验目标 |
|---|---|---|
| 01 · test_review_conflict | 六项 88、四项 false、缺 G0 且来源有误，仍通过且修复列表为空 | 不通过并定位第 1 单元 |
| 02 · test_custom_pdf_evidence | 摘要省略表格，最终写作收不到页码、表头和数值 | 能核对原页、单位和单元格 |
| 04 · h2-only | 缺少 H1 有提示，92.5% 放行 | 阻止结构错误放行 |
| 04 · leading-prose | H1 前有正文，100% 无提示 | 标出首标题问题并阻止放行 |
| 04 · early-term | 指定术语只在前文出现，100% 无提示 | 区分提前出现与本单元覆盖 |
| 04 · placeholder | 三语解释只有问号，100% 无提示 | 不认可占位解释 |
| 04 · short，常规通过用例 | 700 / 1000 字符，88% 且有缺口提示 | 保留提示和现有容忍边界 |

**修复者 Codex** 已验证上述离线流程，A 组两项环境差异仍在。未做真实推理、实际教学质量、历史课程库或真实 PDF 提取验证。若夹具失真，仅撤回对应新增测试或夹具，完整回退点为上述基线，不涉及数据回滚。

**独立审阅待完成。** 请重新跑两种模式，核对消息截取点、反例及 A 组差异。收到审阅确认后再进入后续 Part。
