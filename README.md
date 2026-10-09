# ProfessorAI · 部署与运行指引

AI 驱动的教学平台，使用 React、FastAPI 和 CrewAI，支持按主题生成课程、上传 PDF、阅读讲义、课程问答、练习和学习资料更新。教授式教学模板会自动适配主题，也可使用自定义 Prompt；QA 沿用助教式讲解要求。

本指引对应当前 `main`。命令从项目根目录执行，除非明确写了 `cd frontend`。以下 Linux 服务示例假设安装目录为 `/srv/Professor_AI`，用户名为 `professorai`；按实际路径修改配置。

## 1. 环境要求与本次检测

| 项目 | 部署要求 | 本机检测结果（2026-10-09） |
| --- | --- | --- |
| Python | 推荐 CPython 3.13；项目依赖要求至少 3.11，CrewAI 要求低于 3.14 | 3.13.3，macOS arm64 |
| Node.js | 推荐 Node 24 LTS，至少 24.15.0；也接受 22.22.2+ 的 22 系列或 26+ | 26.5.0 |
| npm | 10+，用 `npm ci` 安装锁定的前端依赖 | 11.17.0 |
| 数据库 | 默认 SQLite；本指引验证 SQLite 部署 | 内置 SQLite，无需独立数据库服务 |
| 模型服务 | 普通 OpenRouter API Key，或已部署模型的 Ollama | 模型配置通过页面保存 |

`.nvmrc` 选择 Node 24；前端 `engines` 覆盖 Vite、ESLint、Vitest 和 jsdom 的共同版本要求。Node 下载见 [官方页面](https://nodejs.org/en/download)，CrewAI 的 Python 限制见 [官方包信息](https://pypi.org/project/crewai/1.14.7/)。Python 3.11/3.12 和其他操作系统没有在本次逐一验证；优先使用已验证的 Python 3.13。

原运行环境的 `.venv` 使用了 `include-system-site-packages = true`，继承大量全局包，`pip check` 因全局 `pandas-stubs` 缺少 `types-pytz` 而失败。项目不需要这两个包。部署应新建隔离环境，而不是照抄该全局环境的 `pip freeze`。

- `requirements.txt`：固定本项目直接运行依赖，包含原先未安装的 Loguru；CrewAI 的间接依赖由 pip 解析。
- pytest 为开发验证工具，按第 7 节单独安装；历史依赖版本可从对应 Git 提交查看。
- `frontend/package-lock.json`：锁定前端依赖；不需要安装名为 `package.json` 的 npm 包。

`requirements.txt` 并非完整的传递依赖锁。本次完整安装版本和验证结果见 [部署交付记录](docs/DEPLOYMENT_DELIVERY.md)。当前 OpenRouter/Ollama 调用使用 CrewAI 的原生兼容接口，无需额外安装 `crewai_tools`、`sentence-transformers` 或 `crewai[litellm]`；CrewAI 自身仍会带入其声明的间接依赖。

## 2. 获取项目与安装后端

```bash
git clone https://github.com/Lynays/Professor_AI.git
cd Professor_AI
git switch main
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip check
```

已有环境时先检查 `.venv/pyvenv.cfg`。新环境应显示 `include-system-site-packages = false`。如果需要重建，先停止使用该环境的服务，再把旧环境重命名留作备份，重新创建 `.venv`；不要在正在运行的服务上替换解释器。

Windows 可用 `py -3.13 -m venv .venv`，随后在 PowerShell 执行 `.\.venv\Scripts\Activate.ps1`；pip 和后端启动命令相同。也可以直接调用 `.\.venv\Scripts\python.exe`，无需激活脚本。Linux 的 Python 3.13、Node 和生产 Nginx 需提前安装；发行版默认 Python 版本可能不同。

## 3. 配置

首次安装才复制配置；已有 `.env` 保留原内容：

```bash
cp .env.example .env
```

本地 `.env` 和 `.idea/` 不纳入 Git，配置模板使用 `.env.example`。生产环境将 `.env` 权限限制为服务用户可读（Linux/macOS 可执行 `chmod 600 .env`）。部署完整仓库，尤其保留 `backend/skills/`、`backend/prompts/` 和根目录 `shared/`；后端运行与前端构建都依赖这些资源。

启动后在网页的「配置模型」页面保存模型参数。仅填写 `.env` 不会自动把配置写入网页读取的 `settings` 表，前端提交课程时仍需要已保存的配置。

- **OpenRouter**：填写普通推理 API Key 和模型 ID，例如提供商列出的 `provider/model`；不要额外加 `openrouter/` 前缀，后端会自动添加。管理密钥不能调用生成接口，可能返回 `401 User not found`。见 [OpenRouter 管理密钥说明](https://openrouter.ai/docs/guides/overview/auth/management-api-keys)。
- **Ollama**：另行安装并启动 Ollama，先下载需要的模型；在页面选择本地模型、填写已安装模型名（不加 `ollama/`），后端默认访问 `http://localhost:11434`。显存、内存及上下文容量取决于模型，长课需要更大的上下文；本次未验证本地模型教学质量。
- 不要把 API Key 写入前端 `VITE_*` 配置、代码或 Git。网页保存的模型密钥位于本地数据库中，数据目录也应按敏感配置保护。

| 后端变量 | 默认值 / 用途 |
| --- | --- |
| `OPENROUTER_API_KEY` / `MODEL_NAME` / `USE_LOCAL_MODEL` | 后端默认模型配置；网页另行保存配置 |
| `OLLAMA_BASE_URL` | `http://localhost:11434` |
| `DATABASE_URL` | `backend/database/professor_ai.db` 的绝对 SQLite URL |
| `STORAGE_DIR` | `backend/storage` |
| `UPLOAD_DIR` / `MARKDOWN_DIR` | `backend/storage/uploads` / `backend/storage/markdown` |
| `VECTOR_DIR` / `PROFILE_DIR` | 预留的数据子目录 |
| `MAX_UPLOAD_BYTES` | `20971520`，即单个 PDF 上限 20 MiB |
| `MAX_PDF_TEXT_CHARS` | `200000`，PDF 文本与提取表格总长度上限 |
| `MAX_GENERATION_CONCURRENCY` | `2`，同一进程同时生成课程的上限 |
| `MODEL_REQUEST_TIMEOUT_SECONDS` | `180`，单次模型请求超时 |
| `TASK_TTL_SECONDS` | `3600`，已结束任务进度的保留时间 |
| `OTEL_SDK_DISABLED` / `CREWAI_DISABLE_TELEMETRY` | 示例设为 `true`，关闭 CrewAI 遥测 |

自定义数据位置时先创建数据库父目录。只修改 `STORAGE_DIR` **不会自动重算**四个子目录默认值，应同步填写 `UPLOAD_DIR`、`MARKDOWN_DIR`、`VECTOR_DIR`、`PROFILE_DIR`；`.env.example` 有完整路径示例。Linux 的绝对 SQLite 路径写成 `sqlite:////绝对路径/文件.db`。

## 4. 本地运行

终端一，在项目根目录：

```bash
source .venv/bin/activate
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --workers 1
```

后端启动时自动创建表、执行现有增量字段升级，并恢复有输入和检查点的未完成课程任务。缺少恢复资料的孤立任务会标为失败。生成课程不等于学生已掌握知识。

终端二：

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

使用 nvm 时，可先在项目根目录执行 `nvm install`、`nvm use`。打开 [本地页面](http://127.0.0.1:5173)，模型配置保存后再生成课程。Vite 开发代理会将 `/api` 转发到后端 8000 端口。

后端检查：

```bash
curl --fail http://127.0.0.1:8000/
```

成功响应包含 `"status":"running"`；接口文档位于 [Swagger UI](http://127.0.0.1:8000/docs)。这只说明服务已启动，不代表 API Key、额度或模型内容质量已通过验证。

生产始终保持一个 Uvicorn worker；内存中的并发槽、后台线程与恢复流程还不支持多进程/多副本共享。调大课程并发请使用 `MAX_GENERATION_CONCURRENCY`，同时评估模型限流和内存。生产不用 `--reload`。

## 5. 前端构建与服务器部署

### 构建静态前端

```bash
cd frontend
npm ci
npm run build
```

产物在 `frontend/dist/`。建议前后端同域，由反向代理把 `/api/` 转发到后端；默认 `VITE_API_BASE_URL` 是 `/api`，无需额外设置。

只有后端独立域名时，才在**构建时**设置，例如：

```bash
VITE_API_BASE_URL=https://api.example.com/api npm run build
```

该变量会进入前端产物，修改后需要重新构建；后端 URL 必须是浏览器可以访问的地址。线上前端不能使用 `http://127.0.0.1:8000/api` 指向服务器，因为浏览器会把它理解成访问用户自己的电脑。同域方式可避免跨域及独立鉴权配置问题。

### Linux：systemd 管理后端

先创建专用服务用户，并使 `/srv/Professor_AI` 归其所有。用服务用户在此目录创建 `.venv`、安装后端依赖、设置 `.env`；构建前端也需要读取仓库根目录的 `shared/`。

```bash
sudo useradd --system --create-home --shell /bin/bash professorai
sudo mkdir -p /srv/Professor_AI
sudo chown professorai:professorai /srv/Professor_AI
sudo -u professorai -H git clone https://github.com/Lynays/Professor_AI.git /srv/Professor_AI
```

随后以服务用户执行第 2～3 节的安装配置。已存在用户或非空目录时不要重复上述创建/克隆命令。完成后：

```bash
sudo cp /srv/Professor_AI/deploy/professorai.service /etc/systemd/system/professorai.service
sudo systemctl daemon-reload
sudo systemctl enable --now professorai
sudo systemctl status professorai
sudo journalctl -u professorai -f
```

[服务模板](deploy/professorai.service) 使用固定工作目录、虚拟环境解释器、单 worker，并给在途课程留出 1800 秒的温和关闭时间。服务用户应有数据库、任务日志和存储目录的写权限。模型调用更慢时按实际情况调整停止等待时间。

### Nginx：HTTPS、访问控制和课程进度流

当前应用没有内置登录或用户隔离，配置接口也能读取保存的密钥。部署到可被他人访问的服务器前，使用 HTTPS 和上游访问控制；示例采用 Nginx Basic Auth，同一套控制覆盖页面、PDF 和所有 `/api` 接口。这个实例仍是共享的单用户教学实例。

[Nginx 模板](deploy/nginx.conf) 需要按实际域名、证书路径、密码文件和项目目录修改。先为域名签发有效 TLS 证书，并准备 `/etc/nginx/professorai.htpasswd`（可用发行版提供的 `htpasswd`，例如 `sudo htpasswd -c /etc/nginx/professorai.htpasswd your-user`；`-c` 只用于首次创建，后续不要覆盖已有用户）。

在 Debian/Ubuntu 风格的 Nginx 安装中，将配置复制到 `/etc/nginx/sites-available/professorai`，再建立 `sites-enabled` 符号链接。其他发行版按其 `http` 配置包含目录加载该 server 块。最后：

```bash
sudo nginx -t
sudo systemctl reload nginx
```

模板中的关键设置：

- `proxy_pass http://127.0.0.1:8000` 不带尾部 URI，保留 FastAPI 要求的 `/api` 前缀。
- `proxy_buffering off`，让 SSE 进度逐条到达浏览器。
- `proxy_read_timeout 1800s`，容纳长任务；后端 SSE 还会发送心跳。
- `client_max_body_size 25m`，为 20 MiB PDF 加 multipart 开销留空间。
- `try_files ... /index.html`，支持刷新 `/lecture` 等 React 路由。

参数语义见 [Nginx 官方代理文档](https://nginx.org/en/docs/http/ngx_http_proxy_module.html) 和 [Uvicorn 部署文档](https://www.uvicorn.org/deployment/)。

Node 只用于安装、测试和构建前端；生产用 Nginx 托管静态产物，不用 Vite 开发服务或 `npm run preview` 承担正式服务。Nginx/systemd 示例需要在目标 Linux 服务器实际校验，本次在 macOS 上验证了后端和前端安装、测试、构建及 HTTP 启动。

## 6. 数据备份、恢复与升级

默认需要持久保存：

- `backend/database/professor_ai.db`：课程、章节、问答、练习、用户资料和保存的模型配置。
- `backend/database/professor_ai.workflow/`：任务输入、检查点、SSE 事件以及 `credentials.key`；密钥用于解密在途任务凭据。
- `backend/storage/`：教材 PDF 和生成讲义等文件。
- `.env`：后端部署配置。

先等待当前任务结束并温和停止服务，再将以上内容**作为一组**备份。自定义数据目录时备份实际路径；旧版可能还保留根目录 `uploads/`、`outputs/`，若数据库仍引用它们，也需保存。不要只备份数据库而遗漏 PDF、Markdown 或 `credentials.key`。

恢复到同一路径最简单：部署同一版代码、还原数据和权限，然后启动服务。讲义/PDF 路径可能是绝对路径，换安装目录后需要检查并迁移记录路径；直接复制数据库不会自动重写这些路径。禁止同时启动两个进程写同一套 SQLite/任务日志。

升级流程：

1. 记录当前提交和依赖版本，备份数据。
2. 等在途课程结束，停止服务（systemd：`sudo systemctl stop professorai`）。
3. 在干净的部署目录执行 `git pull --ff-only`，保留本地 `.env`；有本地代码改动时先单独保存，勿用强制重置覆盖。
4. 用部署虚拟环境安装更新的 requirements；Python 版本或环境隔离方式变化时重建虚拟环境。
5. `frontend` 执行 `npm ci`、`npm run build`，同步更新前后端和 `shared/`。
6. 启动后端，检查根接口、网页和既有课程，刷新浏览器。

后端配置类、模型定义和 Skill 资源都有进程缓存。代码更新后应重新启动后端；只更新磁盘文件可能混用新流程和旧配置，曾导致 `TeachingSpec has no attribute adaptive`。温和退出会等待已接收任务；被强制终止时只能从已持久化检查点恢复，尚未完成的模型调用可能需要重做。

## 7. 验证与常见问题

```bash
# 项目根目录，激活隔离环境后
python -m pip install -r requirements.txt
python -m pip install pytest==9.1.1
python -m pip check
OTEL_SDK_DISABLED=true CREWAI_DISABLE_TELEMETRY=true python -m pytest -q

# 前端
cd frontend
npm ci
npm run test
npm run lint
npm run build
```

后端测试使用临时数据库和模拟模型，不使用真实密钥，也不证明真实模型的教学质量。`requirements.txt` 的直接包升级后，应重新完成安装、依赖一致性检查和回归测试，不要仅验证 `import`。

| 现象 | 排查方法 |
| --- | --- |
| 缺包或 `pip check` 出现 unrelated 包 | 检查 `which python`、虚拟环境隔离状态，使用 `python -m pip`；不要向全局环境补装一长串包 |
| Python 3.14 安装失败 | 使用 Python 3.13；当前 CrewAI 上限 `<3.14` |
| Node engine / Vite / jsdom 错误 | 按 `.nvmrc` 选 Node 24，至少 24.15.0，再执行 `npm ci` |
| 构建找不到 `shared/universal-teaching.json` | 部署完整仓库，保留根目录 `shared/` 与前端的相对位置 |
| `401 User not found` | 核对普通 OpenRouter Key；管理密钥不能用于推理，页面保存后再试 |
| 第一步模型调用成功、后续异常 | 查后端日志和课程任务状态，不要只凭“检查模型配置”提示判断；后端更新后完整重启 |
| PDF 上传 `413` / `422` | 核对 Nginx 与后端大小限制；PDF 必须能提取文本，无 OCR，不支持加密或超长教材 |
| SSE 一直没有逐步进度 | 检查 `/api` 转发、代理缓冲、超时、服务进程数和模型响应时间 |
| `429` | 并发课程已满，待当前任务结束再试 |
| 历史课程正文或 PDF 消失 | 检查文件备份、路径迁移与服务用户读写权限 |
| 页面访问 API 指向 localhost | 使用同域 `/api`，或设置可被浏览器访问的 `VITE_API_BASE_URL` 并重建 |

后端部分异常仍返回通用信息；界面上的“检查模型配置”并不覆盖所有原因。运行控制台或 `journalctl` 的输出可辅助定位，任务状态接口为 `/api/lecture/tasks/{task_id}`。

## 项目与交付文档

- [项目阅读基线](docs/PROJECT_OVERVIEW.md)
- [第一阶段交付](docs/PHASE1_DELIVERY.md)、[第二阶段前端交付](docs/PHASE2_UI_DELIVERY.md)
- [Agent / Skills 交付](docs/AGENT_SKILLS_DELIVERY.md)
- [主题与样式交付](docs/SCHOLARLY_THEME_DELIVERY.md)
- [通用教学模板交付](docs/ADAPTIVE_TEACHING_DELIVERY.md)
- [QA 提示词合并](docs/QA_PROMPT_DELIVERY.md)
- [部署依赖与验证交付](docs/DEPLOYMENT_DELIVERY.md)

历史交付文档保留原验证基线；本 README 是当前安装和部署入口。
