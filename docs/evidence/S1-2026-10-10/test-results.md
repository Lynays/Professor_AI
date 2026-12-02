# S1 验证结果

运行隔离：后端 pytest 进程 cwd 在新建 `/private/tmp` 目录；设置 `PYTHONPATH` 指向本工作树，`DATABASE_URL`、各存储目录、CrewAI storage 均指向新的临时目录。设置 `OPENROUTER_API_KEY=sk-test-only`、`OPENAI_API_KEY=sk-test-only`，使用测试内模拟模型，设置 `OTEL_SDK_DISABLED=true` 与 `DO_NOT_TRACK=1`。因此 Pydantic 不会从仓库 cwd 读取 `.env`。没有对任何现有数据库或服务执行操作。

## 后端

完整测试：**106 passed, 3 failed, 23 warnings**（34.11 秒）。三个失败均为既有 Markdown 哈希基线检查：

1. `tests/test_adaptive_teaching.py::test_all_existing_markdown_remains_unchanged`
2. `tests/test_agent_skills.py::test_all_preexisting_markdown_documents_remain_unchanged`
3. `tests/test_teaching_templates.py::test_all_preexisting_markdown_frozen`

三个断言分别检查 `adaptive-teaching`、`refactor`、`teaching-template` manifest。前后哈希、路径和提交见 `../S0-2026-10-10/markdown-freeze-proposal.md`。没有删除断言或改写任何冻结基线。

一次实现中途的完整套件运行曾显示同样 3 个 Markdown 冻结失败，另有前端 API 源文件哈希失败。之后将 SSE/任务状态客户端移出冻结的 `frontend/src/api/lecture.ts`，复跑后 API 哈希失败消失。当前文件哈希为 `2b942b32c06e9f119fac5142e471b2d4aff2da53d056486d3705299a4b5ca3d7`，与 refactor 前端 API 基线一致。

已通过：`python3 -m compileall -q backend tests`、`git diff --check`。针对 B01/B06/B07 的旧代码快照复现结果见 S0 evidence；新回归最终均包含在 106 项通过用例中。

## 前端

- `npm test -- --run`：4 test files、29 tests passed。
- `npm run lint`：通过。
- `npm run build -- --outDir /private/tmp/.../dist`：通过。

依赖目录使用 `/Users/wanghaoxuan/.codex/worktrees/8274/ProfessorAI/frontend/node_modules` 的只读包文件建立临时符号链接 overlay；Vitest/Vite 可写目录留在本工作树 overlay 内，构建产物写入 `/private/tmp`，结束后已删除 overlay。

无真实模型请求、无部署、未启动或停止用户服务。
