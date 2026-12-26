# Part 06 离线复核

基线为 `ead068145374f8b8f4d7d5a13b3011c6641bdd19`。从独立工作树根目录运行，使用已有依赖环境。以下命令让既有隔离入口同时收集 Part 06 与消息契约测试。入口在导入后端前隔离 SQLite、日志、上传、讲义和 CrewAI 存储，限制外部网络。HTTP 测试用进程内 TestClient 和模拟供应商，不启动监听端口。

```powershell
$env:PYTEST_ADDOPTS = "tests/test_planning_evidence.py tests/test_custom_pdf_evidence.py"
.\.venv\Scripts\python.exe -B -X utf8 tests/fixtures/prompt_workflow/replay.py
```

扩展回归时将 PYTEST_ADDOPTS 设为 `tests/test_planning_evidence.py tests/test_phase1.py tests/test_gemini_integration.py tests/test_unit_repairs.py`，在命令末尾加 `--part-05`。Part 04 的四个结构反例仍按原标记执行。Windows 的文件模式和三处 Markdown 字节哈希断言保持原样。

## 生效范围

- 任务日志仍选 v1 或 v2 组装器。仅 v2 在教学规范版本为 2 的网页自定义或自适应课程中使用三份 evidence-v2 任务资源。v1、已冻结的版本 1 规范和固定模板继续使用原任务正文。旧字段仍可解析，附加证据字段不要求旧模型返回。
- 网页新建通用课程接受原有选择器版本 1 和版本 2，冻结 universal-teaching-v2.json。旧任务按已存规范恢复。自定义原始需求仍以纯文本保存，读回纯文本时使用版本 2 的自定义规范。MCP 通用规范入口保留原有资源。
- 回退时可只将三项资源切回原任务正文，保留证据读取、已冻结计划和已用次数。不要重新解析历史选择器或清理检查点。

## 合成输入和期望交付

“讲傅里叶变换”只确定 topic。三项字符串和特殊要求分别为空字符串和空列表。增加“要求研究生程度”时，仅 depth 增加“研究生程度”。保存的本科入门偏好和推断的高中基础留在 student_profile 中，不能据此改写本次要求。

```json
{"topic":"傅里叶变换","target_audience":"","teaching_style":"","depth":"","special_requirements":[]}
```

| 输入 | 教材交接结果 |
|---|---|
| 无 PDF | 跳过分析，pdf_source 明确无教材，例子须标注自拟 |
| 有 PDF，空对象或无依据地声称相关 | insufficient，保留原页，不能推定已核实 |
| 可读但无相关内容 | unrelated，需要明确原因 |
| 旧摘要且无定位 | unknown，保留原字段，不添加页码 |
| 同名实验表 | 第 1 页和第 2 页各自第 1 表第 2 行第 2 列分别为 11 和 29，表头为距离 (m)，索引从 1 开始 |
| 跨页公式 | 第 1 页 F=ma，第 2 页给出质量不变。任一处不匹配则标记未核实 |
| 第 3 页原表无法提取 | 即使分析漏报，教材交接时也添加 unverified 和原因，重启不重复添加 |
| 表头 speed (m/s)，第 2 页单元格 29 | 只接受完整的 m/s，声称 m 或 s 都降级为 unverified。原表仍是 29 |
| 万元、m²、m³ | 分别按完整标注核对。元、m、m 不能作为这三个单位的替代 |
| 两页教材却引用第 77 页或虚假表值 9999 | 清空无法核对的定位或引文，留下未核实原因，自定义路径也只交付核验后的条目 |

返修基线为 `0d45d978f71744a5be618d1644c9b9f7feabfcb6`。教材分析结果在首次保存前按已提取的分页文本和原表逐条核对，恢复时复核已有定位。单位只按完整表头、明确括注或数值后的完整单位核对。标注含糊、冲突或需要换算时保留原始材料并标注无法确认。原始六项摘要仍是模型概括，字符串匹配不能证明公式正确、条件充分或判断相关性准确。

自定义不调用课程规划。`test_web_upload_through_sdk_and_retry[custom]` 检查实际 SDK 发送给依赖、大纲、检查、写作的定位，含错页、错表、错值、错误公式条件和正确的跨页对照。保留 Part 02 的原页、原表、缺页提示和 40,000 字符预算。两页上传共 6 次调用、七个进度节点。

## 失败反馈

首次规划将第 3 单元目标改为 G09，旧流程只能返回根级校验异常。新版指出 `units[2].goal_ids[0]` 引用了不存在的 G09，并要求从已有目标中选择。只返回安全字段路径、修正提示和受限格式的目标 ID。语法错误样例只指出 JSON 第 2 行第 9 列，以及完整对象要求。错误反馈只用于当次内部重试，重启沿用持久化的规划次数，已接受计划不会重跑。

`test_sdk_json_position_only` 通过 Gemini、OpenRouter、Ollama 的 SDK 和模拟 HTTP 响应复核 Pydantic 的 json_invalid 路径。只提取行列数字，无法定位时仅要求返回合法 JSON。`test_web_upload_through_sdk_and_retry[goal_retry]` 通过实际上传、两页 PDF 提取、CrewAI 和 SDK 序列化验证第二次规划，含一次失败共 14 次调用、七个进度节点。常规模式的 5/6 与 12/13 次调用由既有契约测试覆盖。框架内部格式转换可能另有请求，不改变业务预算。未验证真实模型的提取准确率、教学效果或费用。
