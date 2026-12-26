# Part 10 · 外部授课工具编排示例

以下输入使用合成教材、临时 SQLite 和本地工作区事件队列。响应仅摘录判定所需字段，课程 ID 用 1 代替。可直接调用 FastMCP 工具，也可通过 `prompts/get` 读取 `author_professor_course`。后者提供操作说明，客户端仍需实际执行工具并检查返回值。

## 计划和写入

调用 `get_teaching_specs` 时传 `{"include_course_plan":true}`。默认省略三个新增字段。可选的 `include_templates` 独立生效。

| 响应字段 | 用法 |
| --- | --- |
| `course_plan_schema` | 使用 `CoursePlan.model_json_schema()` 的完整结果 |
| `course_plan_schema_version` | 对按键排序并紧凑编码的 Schema JSON 取 SHA-256，当前为 `sha256:cd9417c4a9826fb7812911a035e3dcab99c5ed5343e4890bbd3e3b7aa6463a99` |
| `course_plan_example` | 通过同一模型校验的中位数微型计划，可直接提交，换主题时重写内容 |

以下 Python 片段中的 `call(server, name, **arguments)` 返回工具的结构化字典。对照 [离线回放](../../tests/test_mcp_authoring.py) 中的同名函数。

```python
specs = await call(server, "get_teaching_specs", include_course_plan=True)
plan = specs["course_plan_example"]
draft = await call(server, "create_lecture_draft", title=plan["title"],
                   topic_request="学习中位数", course_plan=plan)
if not draft["ok"]:
    raise ValueError(draft["error_code"])
assert draft["expected_h1"] == "# 中位数"
assert len(draft["unit_budgets"]) == draft["total_units"] == 6
```

例如只提交 `{"units":[]}` 会得到 `ok=false, error_code=INVALID_COURSE_PLAN`。六个单元的 topics 按顺序拼接必须等于 course_order，目标须全部覆盖，术语按英文名各引入一次。跨单元约束由创建工具复核。写作使用实际返回的 `expected_h1`、`unit_budgets` 和 `terms`。

另一份缓存课样本用 `upsert_lecture_unit` 传入 `{"lecture_id":1,"unit_index":1,"markdown":"# 测试专题\n\n示例。"}`。静态检查通过，篇幅与术语不达标。

```json
{
  "ok": true,
  "ready_to_finalize": true,
  "readiness_scope": "unit_static",
  "interactive_validation": {"ok": true},
  "unit_evaluation": {"score": 35.2, "ratio": 0.3524, "passed": false}
}
```

每次写入都先检查调用结果、静态错误和警告，再检查模板的 `passed`。百分制 score 有舍入，ratio 为 0～1。无模板时评分为 null。根据错误行和 issues 原位覆盖对应索引，每单元至多修复一次，整课复查也共用这一次。仍失败就保留草稿并报告。修复限额属于编排约定，直接调用仍能编辑草稿。

## 分页覆盖表

调用 `import_and_read_pdf` 时用 `{"file_path":"input.pdf","page_start":1,"page_end":20,"max_chars":500}` 重放小样本。默认上限为 40000。后续 file_path 使用首次返回的 pdf_storage_path，远程无权读取时报告限制并停止，不改变文件权限。

| 合成输入 | 实际请求顺序 | 完整返回且核对页标记 | 未核实 |
| --- | --- | --- | --- |
| 21 页短文 | 1～20 → 21 | 1～21 | 无 |
| 首批截断 | 1～20 → 1～10 → 11～20 → 21 | 1～21 | 无 |
| 第 21 页单页截断 | 1～20 → 21，终止该页 | 1～20 | 21～21 |
| 无 PDF | 不调用 | 不适用 | 不编造页码，示例标明自拟 |

另用默认上限复验了两种截断同时出现的情况。1～20 页返回 40000 字符并截断，分批复读分别得到 28070、28079 字符，逐页命中末行标记。第 21 页返回 40000 字符且仍截断，仅该页列入未核实区间。

首批截断时响应含 `{"truncated":true,"has_more_pages":true,"retry_ranges":[[1,10],[11,20]],"next_page_start":null}`。暂不使用残片，递归处理完两个闭区间后，按原批次 has_more_pages 从原 page_end 加一继续。子调用只负责分配给它的范围。单页即使 has_more_pages 为假也先看 truncated。单页截断返回 `retry_ranges=[]` 和相应的 `unverified_pages`，不循环复读，若还有相关页则继续。提取失败、未读或未独立核对的页面均不可引用。

## 整课检查和定稿真值表

仅用 `{"lecture_id":1}` 调用 `validate_lecture_markdown`。直接传正文只会校验该正文。依次写入 1、2、3、3、5、6、7，虽然 completed_units 等于 6，实际索引为 `[1,2,3,5,6,7]`。基线的整课结果只给静态报告和模板问题，现可直接读到 `missing_units=[4]`、`unexpected_units=[7]` 和 `ready_to_finalize=false`。缺口超过 1000 个索引时使用完整的 `missing_unit_ranges`，避免展开超长数组。未指定总数的 custom 草稿只检查到已写最大索引，客户端另核计划终点。

草稿检查与定稿均返回服务端 `semantic_review={"goals":"not_reviewed","facts":"not_reviewed","sources":"not_reviewed"}`。分别报告目标、事实和来源的独立核对结果与依据。静态通过和外部传入的 review_warning 都无法证明已做语义审核。

下表的“可定稿”取整课建议，静态列取整课校验的 ok 或定稿的 static_ok。定稿请求的 ok 表示调用成功。阻断列代表 would_block_without_force。横线表示没有该结果。

| 场景 | 静态 | 可定稿 | 默认阻断 | 定稿 ok | finalized | 完成事件和成功摘要 |
| --- | --- | --- | --- | --- | --- | --- |
| 无此草稿或空稿 | — | — | — | 否 | — | 禁止 |
| 互动有错误 | 否 | 否 | 是 | 是 | 否 | 禁止 |
| 模板缺第 4 单元 | 是 | 否 | 是 | 是 | 否 | 禁止 |
| 同一拒绝条件，显式 force=true | 任一 | 否 | 是 | 是 | 是 | 允许，披露遗留问题 |
| 仅模板低分，直接调用 | 是 | 否 | 否 | 是 | 是 | 允许，披露低分 |
| custom 数量未齐，直接调用 | 是 | 否 | 否 | 是 | 是 | 允许，披露缺口 |
| 索引齐全且仅有警告 | 是 | 是 | 否 | 是 | 是 | 允许，列出警告 |
| 全部通过 | 是 | 是 | 否 | 是 | 是 | 允许 |

编排按整课建议先修正问题，不自动 force。工具沿用既有阻断策略。中短课可直接走 `publish_lecture`，用 `published=true` 判断成功。显式 force 不会跳过空稿或状态检查。未增加付费审核。

拒绝样本直接调用 `finalize_lecture`，参数为 `{"lecture_id":1}`。草稿仍可读，未收到 lecture_completed，响应无链接或成功摘要。

```json
{
  "ok": true, "static_ok": true, "status": "draft",
  "missing_units": [4], "unexpected_units": [7],
  "ready_to_finalize": false, "finalized": false,
  "message": "未定稿，草稿已保留。请检查 errors 和 missing_units。"
}
```

```python
check = await call(server, "validate_lecture_markdown", lecture_id=1)
if not check.get("ok") or not check.get("ready_to_finalize"):
    return {"draft": 1, "issues": check}
# 此处先报告目标、事实、来源的独立核对结论，有实质错误时停止。
result = await call(server, "finalize_lecture", lecture_id=1)
if result.get("finalized") is not True:
    return {"draft": 1, "issues": result}
return {"title": result["title"], "link": result["url"],
        "warnings": result["warnings"], "semantic_review": result["semantic_review"]}
```

## 独立复验

从隔离工作树执行 `python -m pytest -q tests/test_mcp_authoring.py tests/test_mcp_server.py tests/test_course_publish.py tests/test_phase2_mcp.py tests/test_interactive_delivery.py`。新增测试用真实 PDF 提取和 FastMCP 调用，模型构造入口一旦被调用就失败。HTTP/SSE 用例直接发送 JSON-RPC，跳过编排 Prompt，校验权限拒绝、互动错误、原草稿、事件队列和显式强制。离线回放只证明流程行为，不测外部模型遵循率或教学效果。

修复者在 Windows、Python 3.13.13 下复跑上述五个文件，37 项通过。另用 Python 审计钩子单跑新增的 9 项，记录到 9 次目录内 SQLite 连接，目录外 SQLite 连接和非回环网络连接均为 0。网页对照用例通过 SDK 的 MockTransport 回放合成响应。以上记录不代替独立审查。

基线为 `99ee2e34db6a7678686fc661bc0384c6cd3f7f68`。回退时撤销本次提交即可，不改已写入的草稿、数据库、计划快照或共享校验器。
