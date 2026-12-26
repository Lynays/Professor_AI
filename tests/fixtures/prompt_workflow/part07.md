# Part 07 课程大纲离线复核

修复者为 Codex。基线为 `37ebe6f711dc645067b0f3f13bde7c06c9a740cd`，树为 `c6b5dc6dd1df5f0133293e66471f98205a094018`。只消费 Part 06 冻结的 TeachingSpec 和核过定位的 material。没有改规划器、写作器、公开接口、数据库或七阶段顺序。

## 实际入口与复跑

在独立工作树根目录使用已安装依赖的 Python。以下是等价复跑命令，第一条包含消息契约，第二条为原有回归集。隔离入口在导入应用前设置临时 SQLite、上传、日志和讲义目录，并阻止外部连接。

```powershell
$env:PYTEST_ADDOPTS = "tests/test_outline_mapping.py --show-capture=no"
python -B -X utf8 tests/fixtures/prompt_workflow/replay.py
$env:PYTEST_ADDOPTS = "tests/test_phase1.py tests/test_planning_evidence.py tests/test_gemini_integration.py tests/test_unit_repairs.py tests/test_unit_evaluation.py tests/test_final_review_providers.py --show-capture=no"
python -B -X utf8 tests/fixtures/prompt_workflow/replay.py --part-05
```

`test_join_http_sdk_conflicting_review` 和 `test_no_pdf_http_sdk_skip_repair` 走 TestClient 的 POST /api/lecture、SSE、任务状态和课程读取，使用真实分页提取、CrewAI 与 Gemini 兼容 SDK。httpx.MockTransport 截获序列化消息，返回合成响应。无监听端口，无真实推理。基线上 JOIN 在检查后直接写作，另三例无教材仍收到要求分析 PDF 的任务。新版无 PDF 的微积分、文艺复兴各 12 次请求，自定义文艺复兴两节课 5 次。三例同为 45 分，但没有确定缺口，跳过修订。均返回七步和结果。

本次使用 Windows 上现有的 Python 3.13 虚拟环境，只读调用解释器。回归时复用 replay.py 的隔离设置，在当前工作树的 `.pytest_cache/part07-base-*` 和 `.pytest_cache/part07-after-*` 分别创建临时目录，显式指定同一组 13 个测试模块，退出时清理。专项与契约另用入口默认临时目录。

| 测试集 | 基线 | 候选 |
| --- | --- | --- |
| 4 条新增 HTTP/SDK 反例 | 4 失败 | 4 通过 |
| 专项含上述反例，加消息契约 | 未合跑 | 26 + 26 通过 |
| A、B、C 及 00–06 相关回归 | 454 通过，4 失败 | 454 通过，4 失败 |

无新增失败或跳过。原有 4 个失败分别是 test_journal_encrypts_credentials_and_preserves_absolute_cursor 在 Windows 返回 0666 而非 0600，以及 test_all_preexisting_markdown_documents_remain_unchanged、test_all_existing_markdown_remains_unchanged、test_all_preexisting_markdown_frozen 在 checker/backstory.md 遇到 CRLF 字节差异。另按原清单和已有豁免逐项核对，三份清单中受保护的 27、42、45 条 Git 原始内容哈希均匹配，工作树统一换行后也一致。未改历史文档、哈希或权限断言。

## JOIN 目标、单元和教材定位

输入只要求 JOIN。合成教材第 1 页为数据库总览，第 8 页为恢复，二者均不进入本次大纲。以下每行是同一次 HTTP 请求最终保存的完整映射。证据序号从 1 开始，对应 material.evidence，按 Part 06 的原定位读取，不能当成页码。此例均为 text。单元标题与大纲标题相同，主题顺序与 course_order 相同。

| 目标 ID | 目标 | 单元 | 大纲项与主题 | 首次引入 | 前置讲解 | 证据序号 | 教材定位 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| G01 | 解释连接问题 | 1 | 连接问题 | Join | 无 | 1 | 第 2 页 |
| G02 | 解释连接条件 | 2 | 连接条件 | 无 | 基础概念 | 2 | 第 3 页 |
| G03 | 解释内连接 | 3 | 内连接 | 无 | 无 | 3 | 第 4 页 |
| G04 | 解释左连接 | 4 | 左连接 | 无 | 无 | 4 | 第 5 页 |
| G05 | 解释多重匹配 | 5 | 多重匹配 | 无 | 无 | 5 | 第 6 页 |
| G06 | 解释结果核对 | 6 | 结果核对 | 无 | 无 | 6 | 第 7 页 |

## 矛盾报告和检查点

第 2 项缺少规定在使用前讲解的“基础概念”。模型报告给出 `coverage_score=45`、`ordering_ok=false`、`missing_topics=["基础概念"]`、`affected_units=[2]`、`repair_needed=false`。程序在第 5 步保存前把修订标志改为 true，保留分数和原问题，追加第 2 项前置缺口。仅调用一次修订，保留第 2 项教材定位，丢弃对第 4 项案例的无关改写。六次写作都收到同一份完整修订结果。合计 14 次 SDK 请求，规划 1 次、修订 1 次，七个 SSE 步骤。

- `test_reject_revision_before_checkpoint` 检验错误目标、位置、主题互换、重复术语、过晚补足前置、删除或伪造定位、降版和缺单元。拒绝后保留第 5 步与原大纲，无写作。
- `test_resume_uses_frozen_plan_and_rechecks_report` 覆盖第 3 至第 6 步的恢复。已完成的规划和修订不重复执行。`test_conflict_does_not_replan_even_after_restart` 在明确计划冲突或单元越界时中止，不耗用第二次规划。
- `test_mixed_mapping_is_repaired_even_with_a_clean_review` 覆盖部分映射、目标错配和结构性漏报。`test_review_flags_override_false_independently_of_score` 单独检验四种冲突信号。
- `test_two_custom_chapters_can_repair_without_goal_ids` 保留两节自定义结构。`test_legacy_outline_and_dependencies_resume_without_guessing` 保留无法对应计划的旧大纲。

## 版本与回退

四份新任务正文由 v2 注册表加载。v1 保留原资源。两种组装器均补齐检查和修订所需上下文，目标随原有 teaching_spec 送达一次。映射版为 mapping_version 2，部分映射也按新版检查。仅有旧三列表依赖与旧标题、目的、概念的组合沿用旧读取方式，不猜测目标与来源。新依赖显式返回空列表仍检查计划映射。旧版读取路径无法证明逐项对应。程序验证结构、依赖名称与定位有效性，主题是否真正相关、前置判断和教学效果仍需真实课程评估。

如需回退，先将四项任务切回旧资源，保留新字段读取和映射检查直到在途任务完成。完整代码回退点为上述基线。不得清空检查点、重写课程或重置已用规划次数。修复者仅确认离线流程，待 Sari 安排独立审查。
