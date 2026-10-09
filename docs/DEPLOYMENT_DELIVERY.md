# 运行环境与部署交付

日期：2026-10-09。整合基线：`7f33feb`（保留最新 main 的配置清理）。

## 环境检测

实际运行服务使用 macOS arm64、Python 3.13.3、Node 26.5.0、npm 11.17.0。原 `.venv` 启用了系统包继承；CrewAI、Pydantic 等来自全局目录，SQLAlchemy、PyMuPDF、pytest 等来自虚拟环境。原环境 `pip check` 报全局 `pandas-stubs` 缺少 `types-pytz`，而项目没有直接使用它们；Loguru 在原环境中未安装。

本次另外创建 `include-system-site-packages = false` 的临时虚拟环境，从 PyPI 安装修订的 requirements，未修改全局包或正在运行的虚拟环境。前端在保留根目录 `shared/` 的独立项目副本中执行 `npm ci`，没有覆盖原 `node_modules`。

## 修改

- `requirements.txt` 固定本项目 14 个直接运行依赖的版本，保留 CrewAI 1.14.7，补齐日志工具依赖；开发验证另行安装 pytest 9.1.1。
- 沿用最新 main 的单一 `requirements.txt` 入口，保留 `.env` / IDE 配置清理及辅助 requirements 的删除；历史版本可从 Git 查看。本次所有安装包版本另存 `docs/evidence/deployment/python-packages.json`。requirements 不声称锁定全部间接依赖，也不把本机无关科学计算/IDE 包复制进部署依赖。
- `frontend/package.json` 和锁文件同步补充 Node/npm engines；根 `.nvmrc` 选择 Node 24。Node 24 的最低共同要求 24.15.0 来自已安装工具元数据，实际构建验证使用 Node 26.5.0。
- 补全后端配置示例和前端 API 地址示例。`STORAGE_DIR` 与子目录不是动态联动默认值，部署指引要求迁移时显式设置所有目录。
- 重写 README：隔离安装、模型配置、前后端运行与构建、单进程限制、SSE 代理、HTTPS/上游访问控制、数据备份、升级与常见故障。
- 新增 Linux `deploy/professorai.service` 和 `deploy/nginx.conf`，用于明确部署命令及路径；需要在目标服务器替换域名、证书、访问密码文件和服务用户。
- 历史文档哈希回归排除已获用户授权编辑的 README 与 QA Skill，并为最新 main 更新的两份交付文档固定新哈希；其余历史文档仍检查原哈希，所有记录文件仍检查存在。历史清单没有被改写。先前合并 README/QA 后产生的三个快照失败已消除。

## 验证

- 全新 Python 环境安装成功，`pip check` 为 `No broken requirements found`。
- 后端全套 **92 passed**，没有真实模型调用；Loguru 工具可在隔离环境导入。
- 前端干净 `npm ci` 成功，**26 passed**，ESLint 和 TypeScript/Vite build 通过。
- 临时数据库、临时端口、单 Uvicorn worker 启动成功；根接口、设置、课程历史、OpenAPI 均 HTTP 200，测试服务随后正常关闭。
- 证据保存在 `docs/evidence/deployment/`，测试日志去除尾随空格后保存。

## 验证边界

本次验证平台为 macOS arm64、Python 3.13.3、Node 26.5.0。Python 3.11/3.12、Node 22/24、Windows/Linux 的逐平台安装和实际 Nginx/systemd/TLS 部署没有在本机执行；相关版本要求来自依赖声明，服务器模板需在目标机器执行 `nginx -t` 与服务启动检查。

没有升级 CrewAI 或修改课程、问答、练习的业务实现；没有关闭现有课程服务、替换原虚拟环境或迁移用户数据库。已有环境若要正式切换为隔离安装，应按 README 的停止服务、备份与重建步骤操作。第三方包的弃用提示仍可见，功能回归已通过；模型凭据、额度、网络可用性与真实课程质量需另行验证。
