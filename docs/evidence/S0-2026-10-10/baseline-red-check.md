# 修复前实现基线探测

验证方式：将 `7f33febe76d6375a4c8fa72d3e0f6502990a2c9c` 归档到 `/private/tmp`，只叠加本次新增的代表性回归测试，并使用独立 SQLite/存储目录、假凭据与模拟模型运行。此检查发生在实现已经完成之后，用于核实旧实现会暴露这些缺陷；它不是先写测试后修复的红灯过程。

- B01：Markdown 结构与术语用例在旧实现上 5 failed、4 passed（21 deselected）。失败覆盖围栏代码/真实标题区分、Setext 与引用标题、标题位置/重复/空正文，以及可见术语边界。
- B06：课程规划失败场景的单例探测失败；旧实现把 `[PROFESSORAI_TEACHING_TEMPLATE_V1]` envelope 的开头写成初始标题，而非 `SQL 查询基础`。
- B07：任务迁移、旧终态时间、有限清理、过期读不续期、lifespan 清理等 5 项在旧实现上均失败。

B03、B04、B05 未在旧版本快照上执行红灯探测。详细 pytest 原始日志保留在本机 `/private/tmp/professorai-baseline-red-ofqk4g_0/`，其中只有合成数据。
