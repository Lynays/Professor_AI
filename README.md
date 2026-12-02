# ProfessorAI

ProfessorAI 是一个在浏览器里使用的 AI 学习工具。输入想学的主题，或上传一份 PDF 教材，它会生成课程和讲义。阅读时可以提问，也可以做练习。

下面先介绍怎样在 **Windows 电脑上运行**。第一次需要安装软件、下载依赖；以后只要启动程序就能使用。macOS 和 Linux 的操作放在后面。

## Windows：第一次安装

### 1. 安装 Python 和 Node.js

项目需要两个软件：Python 负责生成课程和保存数据，Node.js 负责运行网页。它们都要安装。

| 软件 | 安装哪个版本 | 下载地址 |
| --- | --- | --- |
| Python | **3.13 系列**。当前项目不支持 3.14 | [Python 的 Windows 下载页](https://www.python.org/downloads/windows/) |
| Node.js | **24 系列，至少 24.15.0** | [Node.js 官网](https://nodejs.org/en/download) |

Python 下载页也列出了其他版本，请找到 **Python 3.13**。普通 Intel / AMD 电脑选择 **Windows installer (64-bit)**；ARM 电脑选择 ARM64。运行安装程序时，勾选 **Add python.exe to PATH**，其余选项通常保留默认值。

Node.js 选择 Windows 的安装程序（`.msi`），按提示安装。它会一起安装 npm；npm 是后面用来下载网页依赖的工具，不用单独找。

安装后，按 `Win + R`，输入 `cmd`，按回车，打开“命令提示符”。逐行输入下面三条命令，每条输完按回车：

```bat
py -3.13 --version
node --version
npm --version
```

前两条应分别显示 `Python 3.13.x` 和 `v24.x.x`，第三条显示 npm 的版本号。已经安装 Node 26 的电脑也可以继续使用。如果提示“不是内部或外部命令”，先关闭这个窗口，重新打开再试；仍然不行，检查对应软件是否安装成功。

### 2. 下载项目，打开项目文件夹

打开 [项目的 GitHub 页面](https://github.com/Lynays/Professor_AI)，选择 `main` 分支，点击绿色 **Code** 按钮，再点 **Download ZIP**。

解压 ZIP，建议放在容易找到的位置，例如 `D:\ProfessorAI`。不要直接在压缩包里运行。

打开解压后的文件夹，找到同时包含 `README.md`、`requirements.txt`、`backend`、`frontend` 和 `shared` 的那一层。这就是后面说的“项目文件夹”。请保留整个文件夹，不能只复制 `frontend`。

在资源管理器上方的地址栏里输入 `cmd`，按回车。这样打开的命令窗口已经位于项目文件夹，不需要再输入路径。

### 3. 安装后端需要的包

在刚才的命令窗口里，逐行执行：

```bat
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip check
```

第一条会创建一个叫 `.venv` 的文件夹，把这个项目的 Python 包单独放在里面，避免和电脑上其他项目混在一起。后面的命令会下载 `requirements.txt` 列出的包，第一次可能需要几分钟，请等命令执行完再继续。

最后一条用于检查包有没有安装冲突。显示 `No broken requirements found.` 就通过了。如果安装出现红色报错，先解决报错，后面的步骤暂时不要继续。

这里直接使用 `.venv` 里的 Python，所以不用另外执行“激活虚拟环境”的命令。

### 4. 创建 `.env` 设置文件

**`.env` 是后端读取的本地设置文件**，用来设置上传文件大小、请求等待时间、文件保存位置等。`.env.example` 是项目提供的样板；复制一份并命名为 `.env`，程序启动时就会读取它。

仍在项目文件夹的命令窗口中执行：

```bat
if not exist .env copy .env.example .env
```

这条命令只在 `.env` 不存在时复制，已有设置会保留。第一次安装通常会显示“已复制 1 个文件”。

**初次使用不用修改里面的内容。** 默认设置会把数据保存在项目文件夹里，PDF 不设置文件大小上限。需要查看时，可以执行 `notepad .env`，用记事本打开。

可以在网页首页填写模型和密钥，也可以在 `.env` 中配置部署默认值。服务启动时读取 `.env`，网页保存的配置优先。网页只显示密钥是否已配置。

### 5. 启动后端

后端负责接收网页请求、调用 AI 和保存课程。在同一个窗口执行：

```bat
.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8001 --workers 1
```

看到 `Application startup complete` 和 `Uvicorn running on http://127.0.0.1:8001`，说明后端已经启动。

**让这个窗口保持打开。** 命令一直运行、没有回到输入提示符是正常的。可以在浏览器打开 [后端检查地址](http://127.0.0.1:8001/)，看到包含 `"status":"running"` 的文字就说明能连接到后端。

### 6. 启动网页

再回到资源管理器，在同一个项目文件夹的地址栏输入 `cmd`，打开**第二个**命令窗口。第一个窗口继续运行后端。

在第二个窗口执行：

```bat
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

`cd frontend` 是进入网页代码所在的文件夹。`npm ci` 会按照项目记录的版本安装网页需要的包，只需在首次安装或更新项目后执行。

最后一条启动网页，看到 `http://127.0.0.1:5173/` 后，在浏览器打开 [ProfessorAI](http://127.0.0.1:5173/)。第二个窗口也要保持打开。

### 7. 在网页里设置 AI 模型

ProfessorAI 支持 OpenRouter、Google AI Studio（Gemini）和本地 Ollama。

**使用 Google AI Studio**

1. 在 [Google AI Studio 的 API Keys 页面](https://aistudio.google.com/apikey) 创建或复制 Gemini API Key。
2. 在首页选择 **Google AI Studio**，把密钥填入 **Gemini API Key**。在 **Gemini 模型名称** 填写账户可用的模型 ID，例如 `gemini-4-hydrogen`。请从 [Gemini 兼容接口文档](https://ai.google.dev/gemini-api/docs/openai) 核对模型 ID。
3. 点击 **保存并进入课堂**，输入主题生成课程。之后回到首页，密钥输入框显示「已配置，留空继续使用」。

也可以将 `MODEL_PROVIDER=gemini` 和 `GEMINI_API_KEY` 配置在 `.env`。重启后端后，首页会显示已配置的密钥状态，可以只填写模型名并保存。部署密钥轮换方法见[服务器部署指引](docs/SERVER_DEPLOYMENT.md#gemini-配置与密钥轮换)。

**使用 OpenRouter**

1. 在 [OpenRouter](https://openrouter.ai/) 注册账户，准备可用的 API Key，并确认账户有可用额度。API Key 就是允许这个项目调用你账户下模型的密钥，调用费用由模型服务收取。
2. 网页首页选择 **OpenRouter**，把密钥填入 **OpenRouter API Key**。
3. 在 **OpenRouter 模型名称** 中填写你要使用的模型 ID。请从 OpenRouter 的模型页面复制准确名称，例如格式为 `提供商/模型名`；不要额外加上 `openrouter/`。
4. 点击 **保存并进入课堂**，然后输入想学的主题，或上传教材 PDF，开始生成课程。

请使用普通模型调用密钥。[管理密钥](https://openrouter.ai/docs/guides/overview/auth/management-api-keys) 用于管理账户，不能用于生成课程。不要把密钥发给别人，也不要上传到 GitHub。

如果已有 Ollama：先启动 Ollama，确认需要的模型已下载，再在首页选择 **本地 Ollama**，填写已安装的模型名，点击 **保存并进入课堂**。这种方式不需要 OpenRouter 密钥，但电脑的内存、显存和模型能力会影响生成速度与效果。

## Windows：以后怎么启动和关闭

安装完成后，不需要每次重新安装包或复制 `.env`。

在项目文件夹打开第一个命令窗口，启动后端：

```bat
.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8001 --workers 1
```

在项目文件夹再打开第二个命令窗口，启动网页：

```bat
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

然后打开 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)。之前保存的模型设置和课程会保留。

不用时，最好先等课程生成结束，再分别在两个命令窗口按 `Ctrl + C` 停止程序。如果网页窗口问“终止批处理操作吗”，输入 `Y` 并回车，之后就可以关闭窗口。

## macOS / Linux 怎么运行

同样需要 Python 3.13 和 Node 24（至少 24.15.0）。下载并解压完整项目后，打开终端，用 `cd` 进入包含 `requirements.txt` 的项目文件夹，再执行：

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip check
[ -f .env ] || cp .env.example .env
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8001 --workers 1
```

创建 `.env` 的命令同样会保留已有文件。让这个终端保持运行，再打开第二个终端，进入同一项目文件夹：

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

浏览器访问 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)，按上面的说明在网页中配置模型。以后启动时，第一个终端只需进入项目文件夹，执行 `source .venv/bin/activate` 和后端启动命令；第二个终端进入 `frontend` 执行网页启动命令。关闭时分别按 `Ctrl + C`。

## 常见问题

| 遇到的情况 | 可以先这样检查 |
| --- | --- |
| 提示找不到 `requirements.txt` | 命令窗口开错了文件夹。回到同时包含 `backend`、`frontend`、`shared` 的项目文件夹，再打开窗口。 |
| 提示找不到 `.venv\Scripts\python.exe` | 检查是否在项目文件夹，以及创建 `.venv` 的命令是否成功。 |
| `py -3.13` 找不到 Python | 确认安装的是 Python 3.13。若 `python --version` 显示 3.13，可以把创建环境那条命令改为 `python -m venv .venv`。 |
| PowerShell 提示禁止运行 `npm.ps1` | 按本文方式打开 `cmd` 再执行命令，或者在 PowerShell 中用 `npm.cmd` 替代 `npm`。 |
| 安装包长时间没有完成 | 首次会下载较多文件。若已经报网络超时，检查网络后重试对应安装命令。 |
| 网页提示无法连接服务器 | 检查第一个窗口里的后端是否还在运行，以及后端检查地址能否打开。 |
| 提示 8001 或 5173 端口已被占用 | 检查是否已经启动过本项目，先停止之前的窗口，再启动一次。 |
| 显示 `401 User not found` | 检查 OpenRouter 密钥是否有效、是否误用了管理密钥，改好后在网页重新保存。 |
| Gemini 提示密钥无效、模型不可用或达到配额 | 在 AI Studio 核对密钥权限、模型 ID 或用量，回到首页更新配置后重试。 |
| 课程生成失败，但密钥看起来没问题 | 查看第一个命令窗口最后的错误。页面上的“检查模型配置”只是通用提示，也可能是模型超时、网络问题或程序错误。 |
| PDF 上传失败 | 教材需要能提取文字；纯扫描图片暂不支持识别文字。 |

如果需要别人帮你排查，请提供失败时的页面提示和后端窗口最后一段报错，先遮住其中的密钥。

## 课程保存在哪里？怎么备份？

默认保存在项目文件夹中，关闭浏览器不会删除课程。需要备份或搬到另一台电脑时，先等生成完成并停止程序，再一起保存：

- `backend/database/professor_ai.db`：课程记录、问答、练习和模型设置。
- `backend/database/professor_ai.workflow` 文件夹：任务恢复资料及其密钥。
- `backend/storage` 文件夹：上传的 PDF 和生成的讲义。
- `.env`：这台电脑的后端设置。

这些文件可能包含你的教材和模型密钥，请妥善保存。换到不同安装路径时，已有课程的文件路径可能需要调整，详细说明见 [服务器部署与备份指引](docs/SERVER_DEPLOYMENT.md)。

## 想部署到服务器，或了解技术细节？

上面的方式适合在自己的电脑上使用。如果要通过域名访问、开机自动运行，请看 [服务器部署指引](docs/SERVER_DEPLOYMENT.md)，其中有 Linux、Nginx、HTTPS 和服务启动配置。

依赖版本和测试结果见 [运行环境检测记录](docs/DEPLOYMENT_DELIVERY.md)。本次安装与运行测试在 macOS 上完成；Windows 命令已按其用法整理，但尚未在 Windows 机器上实际验证。

项目的历史修改说明保存在 [`docs`](docs) 文件夹中。
