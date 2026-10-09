# ProfessorAI

AI 驱动的教学平台。React + FastAPI + CrewAI，支持生成讲义、PDF 阅读、课程问答、课后练习和学习资料。

输入你想学习的主题后，系统会按教授式教学模板自动规划该主题的课程，也可以选择自定义 Prompt。后端已通过 Codex 重构，安装和运行步骤见下文。

## 文档

- [项目阅读基线](docs/PROJECT_OVERVIEW.md)：第一阶段之前的源码结构与问题记录。
- [第一阶段施工标准](docs/PHASE1_STANDARD.md)：缺陷编号、范围与验收条件。
- [第一阶段交付报告](docs/PHASE1_DELIVERY.md)：已完成修改、验证证据、接口变更与剩余限制。

- [第二阶段前端施工标准](docs/PHASE2_UI_STANDARD.md)：UI、交互缺陷与验收条件。
- [第二阶段前端交付报告](docs/PHASE2_UI_DELIVERY.md)：页面改版、修复、截图和测试步骤。

后续每次施工都应新增对应交付报告，不覆盖历史交付记录。

## 本地运行

Python 建议使用独立虚拟环境；环境配置可参照 .env.example，不覆盖已有密钥配置。本地 .env 和 .idea/ 不纳入 Git；仓库保留 .env.example 作为配置模板。

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

启动时自动建表并进行第一阶段需要的增量字段升级；不会删除已有数据。启动会将上次中断的生成任务标记为失败。当前只支持单进程运行，不要增加多个 Uvicorn worker。

```bash
cd frontend
npm ci
npm run dev
```

默认前端通过 /api 代理访问后端。生产部署需配置反向代理；如后端为独立地址，可设置前端 VITE_API_BASE_URL，例如 http://127.0.0.1:8000/api。

在首页填写 OpenRouter 密钥和模型名，或勾选本地模型并填写 Ollama 模型名。实际可用模型以提供商或本地服务为准。

## 验证

以下步骤供开发者验证代码；普通使用者按本地运行步骤安装即可。

```bash
python3 -m pip install -r requirements.txt
python3 -m pip install 'pytest>=8,<10'
python3 -m pytest -q
cd frontend
npm run build
npm run lint
```

requirements.txt 仅包含后端运行依赖，测试工具 pytest 由开发者按需单独安装。后端测试使用临时数据库和模拟 AI，不调用真实提供商、不消耗模型额度。
