# 在服务器上部署 ProfessorAI

如果只想在自己的电脑上使用，请按 [README](../README.md) 操作。本页用于把项目放到 Linux 服务器上，让浏览器通过域名访问。

下面假设安装目录为 `/srv/Professor_AI`，服务用户为 `professorai`。请先安装 Python 3.13、Node 24（至少 24.15.0）、Git 和 Nginx。这些命令需要服务器管理员执行；不同发行版的安装方式可能不同。

## 为什么需要这些服务

Python 后端负责生成课程和保存数据。Node 用来把网页代码打包；打包完成后由 Nginx 提供网页，并把网页发来的请求转交给后端。systemd 则负责开机启动后端、记录日志，以及进程异常退出后的重启。

当前应用没有登录和用户隔离，能访问接口的人也可能读取保存的模型密钥。因此，下面的模板同时设置 HTTPS 和访问密码，适合个人使用的服务器实例。

后端只启动一个进程，命令中的 `--workers 1` 请保留。目前任务恢复和并发控制不能在多个进程之间共享。

## 构建前端并部署到 Linux 服务器

### Linux：systemd 管理后端

先创建专用服务用户，并使 `/srv/Professor_AI` 归其所有。用服务用户在此目录创建 `.venv`、安装后端依赖、设置 `.env`；构建前端也需要读取仓库根目录的 `shared/`。

```bash
sudo useradd --system --create-home --shell /bin/bash professorai
sudo mkdir -p /srv/Professor_AI
sudo chown professorai:professorai /srv/Professor_AI
sudo -u professorai -H git clone https://github.com/Lynays/Professor_AI.git /srv/Professor_AI
```

随后以服务用户进入 `/srv/Professor_AI`，按下文安装后端：

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
[ -f .env ] || cp .env.example .env
chmod 600 .env
```

`.env` 是后端的本地设置文件。模板的默认值可用于初次启动，模型密钥在网页首页填写；已有 `.env` 时命令会保留它。已存在用户或非空目录时不要重复上述创建/克隆命令。完成后：

```bash
sudo cp /srv/Professor_AI/deploy/professorai.service /etc/systemd/system/professorai.service
sudo systemctl daemon-reload
sudo systemctl enable --now professorai
sudo systemctl status professorai
sudo journalctl -u professorai -f
```

[服务模板](../deploy/professorai.service) 使用固定工作目录、虚拟环境解释器、单 worker，并给在途课程留出 1800 秒的温和关闭时间。服务用户应有数据库、任务日志和存储目录的写权限。模型调用更慢时按实际情况调整停止等待时间。

### 构建静态前端

在 `/srv/Professor_AI` 打开命令窗口，执行下面的命令。完成后 Nginx 才能读取打包好的网页。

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

### Nginx：HTTPS、访问控制和课程进度流

当前应用没有内置登录或用户隔离，配置接口也能读取保存的密钥。部署到可被他人访问的服务器前，使用 HTTPS 和上游访问控制；示例采用 Nginx Basic Auth，同一套控制覆盖页面、PDF 和所有 `/api` 接口。这个实例仍是共享的单用户教学实例。

[Nginx 模板](../deploy/nginx.conf) 需要按实际域名、证书路径、密码文件和项目目录修改。先为域名签发有效 TLS 证书，并准备 `/etc/nginx/professorai.htpasswd`（可用发行版提供的 `htpasswd`，例如 `sudo htpasswd -c /etc/nginx/professorai.htpasswd your-user`；`-c` 只用于首次创建，后续不要覆盖已有用户）。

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

## 数据备份、恢复与升级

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

## 需要调整后端设置时

打开项目根目录的 `.env`，修改后重启后端。一般只在修改文件存放位置、上传大小或模型请求等待时间时需要这些设置。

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

自定义数据位置时先创建数据库父目录。只修改 `STORAGE_DIR` **不会自动重算**四个子目录默认值，应同步填写 `UPLOAD_DIR`、`MARKDOWN_DIR`、`VECTOR_DIR`、`PROFILE_DIR`；[`.env.example`](../.env.example) 有完整路径示例。Linux 的绝对 SQLite 路径写成 `sqlite:////绝对路径/文件.db`。

## 开发者验证

以下命令供修改代码后检查使用，普通安装不需要执行测试。

```bash
.venv/bin/python -m pip install pytest==9.1.1
.venv/bin/python -m pip check
OTEL_SDK_DISABLED=true CREWAI_DISABLE_TELEMETRY=true .venv/bin/python -m pytest -q
cd frontend
npm run test
npm run lint
npm run build
```

测试使用临时数据和模拟模型，不消耗真实模型额度。已完成的安装和测试结果见 [运行环境检测记录](DEPLOYMENT_DELIVERY.md)。服务器模板仍需在目标 Linux 机器上检查和试运行。
