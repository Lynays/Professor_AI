# B08 Markdown 冻结例外提案（待批准）

本提案只记录当前哈希差异，不修改历史 Markdown、Skill、原始 manifest 或测试。当前三个冻结测试分别遍历以下 manifests：`refactor`、`teaching-template`、`adaptive-teaching`。

|路径|受影响 `baseline_name`|`old_sha256`|`new_sha256`|`change_commit`|差异原因|批准状态|
|---|---|---|---|---|---|---|
|`README.md`|`refactor`, `teaching-template`, `adaptive-teaching`|`37bd3a385974fafdbe2c999ec13ada0195de959edd5d42a7c152d035cd31fdc5`|`f0f2c2a9e22188ad466753c8a26e2350ea4f90f02330815efe619f192eb2024a`|`7f33febe76d6375a4c8fa72d3e0f6502990a2c9c`|记录 `.env`/`.idea` 不跟踪；运行依赖统一为 `requirements.txt`，测试工具单独安装。|用户此前明确要求清理本地配置并保留单一面向最终使用者的依赖清单；本次 B08 allowlist 仍待批准。|
|`docs/PHASE1_DELIVERY.md`|`refactor`, `teaching-template`, `adaptive-teaching`|`f5e7b6cb67961a5669ab8dcfa7f47e82b9f09a36dd2fef57b2496da8de3189c6`|`36cbb286008b7ad8de90520c42977779b37eef0aa42b701dffabdbb82706d143`|`7f33febe76d6375a4c8fa72d3e0f6502990a2c9c`|历史验收环境说明改为当前统一运行依赖文件，并说明 pytest 单独安装。|本会话没有针对该历史交付文档具体内容的单独批准；待批准。|
|`docs/AGENT_SKILLS_DELIVERY.md`|`teaching-template`, `adaptive-teaching`|`b3edf76b56e2e94f0fce32246572f6298605725129cedf0778aeedf728a7c78c`|`8959713613eabcfa59d3d793855c7ae80d0e3104c6bde468a90c7cdb123ca65b`|`7f33febe76d6375a4c8fa72d3e0f6502990a2c9c`|历史运行说明改为 `requirements.txt` 与单独安装 pytest。|本会话没有针对该历史交付文档具体内容的单独批准；待批准。|
|`backend/skills/answer-question/SKILL.md`|`teaching-template`, `adaptive-teaching`|`8ecec9a37e73fdc48c4bd3db5630f06fc5355161d33b50f3f29d088f7ddf5232`|`ef3ce23a5ff179170dfe60a0ca16b81a0b7533498cc8158015470d5311c82c5a`|`d3bb29ae32d22e7cdc86c793c3bf17ed8738c13b`|历史提交把中文 QA 指令合并为扩展版英文问答教学提示词，并加入只读资源路径。|没有找到本会话对该 Skill 文本变更的明确批准；待用户审阅/批准。|

建议在用户批准后新增 `docs/evidence/markdown-policy/approved-changes.json`，每个 `(path, baseline_name)` 记录一条不可通配的例外，包含本表哈希、提交、批准引用和原因；检查器接受原哈希或精确批准的新哈希，并保留“未登记修改仍失败”的反例。当前没有创建该文件，也没有更改三个历史测试。
