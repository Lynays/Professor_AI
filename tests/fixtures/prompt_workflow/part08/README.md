# Part 08 写作交付与恢复

修复者为 Codex。基线为 `de37b25f134487992da41448c8144dde9b3154bf`，验收树为 `7915d19b589a29e56eb6d25f310c1e13b4abb9c5`。分支为 `codex/prompt-workflow-08-bb27`，工作树为 `C:/Users/whiyk/.codex/worktrees/bb27/Professor_AI`。仅确认离线流程，独立审查待签。

## 实际交付

基线的单元请求在 Agent 目标中仍要求完整讲义，自定义短证明的任务禁止教材体和定义先行。两条 HTTP 反例均在基线上失败。新版继续使用 `write-lecture`，由 `backend/runtime/agent_runtime.py` 在 v2 读 `backend/skills/write-lecture/writing-v2.yaml`，一次选择角色、目标、背景和正文，保留共同边界及一次完整互动规范。用户明确指定的自定义角色保留。专业规划角色仍为上下文数据。

以下是 SDK 序列化后、MockTransport 收到的完整 messages 数组。只用合成输入、合成教材和空画像，不含请求头、上传路径或凭据。重复教学检查文字是离线长度夹具。

| 原始消息 | 写作范围 | 可核对内容 |
| --- | --- | --- |
| [整课](course.json) | 日语教材式短证明 | 原始要求限 120 字，先定义再证明。摘要故意写成口头长讲。无六单元要求和长课预算，单次写作 |
| [首单元](first.json) | G01，连接问题 | 仅引入 Join，证据 1 在第 2 页。前文为空 |
| [中间单元](middle.json) | G03，内连接 | 证据 3 在第 4 页。已有 R 和 S、青松店案例及白石店问题 |
| [末单元](last.json) | G06，结果核对 | 证据 6 在第 7 页。保留第三单元推演及开篇问题 |
| [修订](revision.json) | 仅第 1 单元 | 原稿和定位意见仅交给该单元。复审核对新增 K 和第 2 至 6 单元的引用 |

`backend/workflows/lecture_flow.py` 将定稿大纲、需求摘要和教材的类型化副本交给自定义写作，保留 Part 02 的原文预算。模板路径在 `backend/teaching_templates/writer.py` 复用冻结快照。遵守 Part 07 的完整只读 `teaching_spec`、`outline` 和 `material` 契约，故其他单元的计划和教材索引仍可见。写作只取 `unit` 中的目标、主题、预算、术语、大纲项和原证据编号。`pdf_source` 按映射提供原句、公式条件页或指定表头与原行，没有分配时不推测。旧版无映射大纲沿用全量教材和原单元顺序，不推断位置。

完整 `previous_lecture` 保留。每次从选定正文重新派生 `continuity`，不另存摘要。目标编号表示已写单元的目标分工。术语区分出现和定义，符号、例子和问题摘录原文。带映射的批量修订在复审决定前用首审原文隔离同批候选。旧版无映射路径按 Part 03 继续传递已选稿的前文。早期修改触发原有复审中的 `continuity_check`，列出需复核的后续单元和仍被使用的已删除记号或术语定义。不改变评分、修订目标、调用上限或七阶段顺序。

## 中断对照

[恢复前后记录](resume.json) 对每个 messages 数组按 UTF-8、保留 Unicode、紧凑 JSON 计算 SHA-256，对完整前文按 UTF-8 原文计算。未中断为 16 次调用，含一次规划、一次大纲修订、六次初稿、两次审核和一次局部修订。以两单元检查点重放，第三单元持久化后抛出模拟进程中断，再通过应用启动恢复同一任务。另以第三单元检查点独立恢复一次。

| 观察点 | 未中断 | 中断后重放 |
| --- | --- | --- |
| 第 3 单元写作前 | 前文 3003 字符，摘要值前缀 `60a7bf9e1f6e` | 完整 SDK 消息一致，写一次即中断 |
| 第 3 单元提交后 | 第 4 单元前文 5001 字符，摘要值前缀 `582c3827dcc3` | 两次恢复均从第 4 单元起，无重复生成 |
| 余下六次调用 | 4、5、6、初审、修订 1、复审 | 六组消息逐项一致，SSE 七步、详情和正文一致 |

## 离线验证

新增 [test_writing_delivery.py](../../../test_writing_delivery.py) 走 FastAPI TestClient 的 POST /api/lecture、SSE、状态和详情。真实 CrewAI 和 Gemini 兼容 SDK 在 httpx.MockTransport 停止，SQLite、日志和文件均在独立临时目录中，无监听端口。其他夹具用 Agent 级探针。更新 `probe.py` 的三种目标映射、`test_agent_skills.py` 的新角色映射和 `test_prompt_contracts.py` 的 v2 四层断言。保留 v1 断言及 Part 02、03、04、07 测试原文件。

| 新增测试 | 正反例 |
| --- | --- |
| test_custom_short_proof_http_sdk | 语言、结构、长度与冲突摘要，无 PDF，不引入模板 |
| test_unit_scope_revision_and_sqlite_restart | 真实 PDF 分页、六单元同一修订稿、案例延续、问题回收、一次修订和断点 |
| test_mapped_sources_preserve_formula_conditions_and_table_rows | 跨页公式、指定表行、未指定行与空证据 |
| test_rejected_rule_draft_never_enters_continuity | 首稿被淘汰、重试稿被淘汰，两种情形 |
| test_batch_revision_isolated_until_reaudit_even_on_restart | 同批待复审候选隔离、旧记号后续引用、部分回滚及恢复 |

使用 Windows Python 3.13.13、项目 requirements.txt 与 pytest 9.2.0。基线复制自改动前工作树的 445 个 Git 跟踪文件，逐个校验字节，临时副本 `.pytest_cache/original` 已在对照结束后清理。基线和候选使用同一解释器、同一组环境变量及入口，临时目录分别为 `.pytest_cache/part08-control` 和 `.pytest_cache/part08-final`。复跑时从相应快照根目录执行以下等价命令。脚本在 pytest 结束后释放 SQLite 连接以便 Windows 清理。replay.py 已自动加入 test_prompt_contracts.py。

```powershell
$env:MODEL_PROVIDER = 'ollama'
$env:MODEL_NAME = 'offline-test'
$env:OLLAMA_BASE_URL = 'http://ollama.test'
$env:TEMP = $env:TMP = (New-Item -ItemType Directory -Force .pytest_cache/part08-replay).FullName
$env:PYTEST_ADDOPTS = '--show-capture=no -ra ' + ((Get-ChildItem tests/test_*.py -Exclude test_prompt_contracts.py | ForEach-Object { 'tests/' + $_.Name }) -join ' ')
@'
import gc, pytest, runpy
main = pytest.main
def run(args):
    result = main(args)
    from backend.database.db import engine
    engine.dispose()
    gc.collect()
    return result
pytest.main = run
runpy.run_path('tests/fixtures/prompt_workflow/replay.py', run_name='__main__')
'@ | .\.venv\Scripts\python.exe -B -X utf8 -
```

专项将 PYTEST_ADDOPTS 的测试路径替换为 `tests/test_writing_delivery.py`。Part 07 的四类 P1 用 `tests/test_outline_mapping.py -k 'revision_identity or local_operations or move_keeps or custom_concept'`，覆盖单元移动后保留证据、自定义增删、计划外章节删除、自定义局部换序及相应拒绝和恢复路径。

## 结果

| 运行 | 通过 | 失败 | 跳过 |
| --- | ---: | ---: | ---: |
| 同配置基线全量 | 690 | 4 | 0 |
| 最终候选全量 | 696 | 4 | 0 |
| Part 08 新增 6 项与既有消息契约 | 32 | 0 | 0 |
| Part 07 四类 P1 专项 | 87 | 0 | 0 |
| Part 02、03、04、07、08 与恢复、快照、消息契约 | 261 | 0 | 0 |

各专项有重叠，不相加。261 项复跑用以下路径替换 PYTEST_ADDOPTS 中的测试路径，保留入口自动加入的消息契约。

```text
tests/test_custom_pdf_evidence.py tests/test_unit_repairs.py tests/test_unit_evaluation.py tests/test_outline_mapping.py tests/test_writing_delivery.py tests/test_teaching_templates.py::test_unit_checkpoint_resume_skips_accepted_parts tests/test_adaptive_teaching.py::test_adaptive_api_freezes_final_topic_plan_for_qa_practice_grading
```

初跑基线未指定离线模型名，互动注入测试构造 Agent 时失败，临时库退出时仍有连接占用。补齐上面的统一配置后重跑。中间候选曾将自定义大纲提前转换为字典，四个条件分支均触发既有类型断言。已改为复制原类型并重新跑全量。

三项历史 Markdown 原始字节检查均在 `backend/prompts/checker/backstory.md` 首次失败。按已有清单及豁免重新核对，27、42、45 项的 Git 原始内容和统一为 LF 的工作树内容全部匹配。另有 `test_journal_encrypts_credentials_and_preserves_absolute_cursor` 在 Windows 读到 0666，断言要求 0600。没有改动历史文件、清单或权限断言，未核验 Windows ACL。

## 局限和回退

符号和问答匹配是文本线索，不能证明语义正确、任意改写后的问题均已解决或学习者已掌握目标。没有测试真实模型遵循程度、教学效果、浏览器渲染、实际断电或已发送但未落盘的供应商请求。未接触生产数据，不部署、不推送。

若出现串稿、引用丢失或恢复消息不一致，可仅对写作设置 `AgentRuntime(overrides={"write-lecture": "v1"})` 恢复旧资源和交付方式。完整代码回退点为上述基线。保留原课程、检查点、已接受单元、已用额度和修复记录。
