# ProfessorAI MCP 接入指南（Codex CLI / Antigravity）

通过内置的 MCP（Model Context Protocol）服务，您可以直接让 **Codex CLI** 或 **Antigravity（AGY）** 充当 ProfessorAI 的外部教学大脑：复用本地教学规范、双轨可互动组件质检、PDF 教材与表格提取、课后练习闭环及三态智能窗口调度，同时与既有网页 CrewAI 流程完全共存。

---

## 1. 环境前置确认

确保已在项目根目录完成过一次基础依赖安装：

```bat
.venv\Scripts\python.exe -m pip install -r requirements.txt
cd frontend && npm ci
```

---

## 2. 本机 `stdio` 接入配置（推荐）

默认以 `stdio` 启动，无需常驻进程，也无需手动启动后端或前端——在建课时，MCP 会自动探活并执行三态窗口调度：

- **情况 A（网页已开且空闲）**：原子锁住空闲窗口并跳转至 `/lecture/{id}`，每写完一单元无闪烁刷新正文，定稿后解锁问答与练习。
- **情况 B（网页均在生成课程）**：不抢占或打断当前窗口，在后台独立写库并实时刷新侧边栏「学习记录」。
- **情况 C（前后端未启动或标签页全关）**：在后台独立拉起 `:8001` 与 `:5173`（关闭客户端后不退出），自动打开默认浏览器直达课程页。

### Antigravity（`mcp_config.json`）

```json
{
  "mcpServers": {
    "professor-ai": {
      "command": "E:\\Project\\Professor_AI\\.venv\\Scripts\\python.exe",
      "args": ["-m", "backend.mcp"],
      "cwd": "E:\\Project\\Professor_AI"
    }
  }
}
```

### Codex CLI（`~/.codex/config.toml` 或 `.codex/config.toml`）

```toml
[mcp_servers.professor_ai]
command = "E:\\Project\\Professor_AI\\.venv\\Scripts\\python.exe"
args = ["-m", "backend.mcp"]
cwd = "E:\\Project\\Professor_AI"
```

> 若在 macOS / Linux 上使用，请将 `command` 与 `cwd` 替换为对应 `.venv/bin/python` 与仓库绝对路径。

---

## 3. 可选远程 Streamable HTTP MCP（云服务器 / 局域网）

如需让本地 Codex / AGY 连接部署在远程服务器上的 ProfessorAI，在服务器的 `.env` 中启用：

```env
MCP_HTTP_ENABLED=true
MCP_HTTP_TOKEN=请替换为高强度随机密钥
```

重启后端后，FastAPI 会将同一套 MCP 服务挂载到 `/mcp`（同时兼容 `/mcp/`），并强制校验 `Authorization: Bearer <MCP_HTTP_TOKEN>`（缺失或错误一律返回 `401`）。

> 安全说明：远程 HTTP MCP 模式默认禁止通过 `markdown_file_path` / `file_path` 读取服务器本地任意路径（请直接内联传入 `markdown` 正文）。如确需从服务器指定目录导入，可在 `.env` 中显式配置 `MCP_ALLOWED_IMPORT_DIRS` 目录白名单。

---

## 4. 可用能力一览

### Resources（只读规范）
- `professor://specs/universal-teaching`：通用 90 分钟自适应教授式教学规范
- `professor://specs/templates`：内置课程模板列表
- `professor://specs/interactive-blocks`：双轨互动组件规范与 `ProfessorViz.reportState` 上报限额
- `professor://specs/skills/{skill_name}`：按白名单读取教学 Skill 指导
- `professor://profile/current`：当前学生偏好与证据画像

### Tools（核心写课、质检、练习与修订）
- `get_student_context` / `get_teaching_specs`
- `import_and_read_pdf` / `list_lectures` / `get_lecture`
- `create_lecture_draft` / `upsert_lecture_unit` / `validate_lecture_markdown` / `finalize_lecture` / `publish_lecture`
- `save_practice_set` / `list_pending_practices` / `submit_practice_grades`
- `get_lecture_learning_feedback` / `revise_lecture` / `rollback_lecture_revision` / `update_student_learning_profile`

### Prompt（标准编排模板）
- `author_professor_course(topic, pdf_path="", style="adaptive")`

---

## 5. 排障与日志位置

- 自动拉起日志：`backend/storage/logs/backend-autostart.log` 与 `frontend-autostart.log`
- 修订前自动备份：`backend/storage/markdown/revisions/{lecture_id}_{timestamp}.md`（每课自动保留最近 5 份）
- 如需关闭自动拉起或自动弹浏览器，可在 `.env` 中设置：
  - `MCP_AUTO_LAUNCH=false`
  - `MCP_AUTO_OPEN_BROWSER=false`
