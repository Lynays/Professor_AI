# 可切换书香主题交付

日期：2026-10-08。分支：`codex/scholarly-theme`，基于 `codex/teaching-agent-skills` 的 `2b174ec`。施工标准见 [SCHOLARLY_THEME_STANDARD.md](SCHOLARLY_THEME_STANDARD.md)。

## 交付效果

新增「书香」主题，原有风格命名为「轻盈」并保持默认。设置、课堂、练习和学习资料页均可即时切换。

书香主题采用暖纸白、墨色、松绿和细黄铜色分隔线。讲义、练习和阅读标题使用系统衬线字体；导航和表单保留苹果风的系统无衬线字体、圆角、半透明层次与分段选择器。代码保持等宽字体，公式保留 KaTeX 字体，PDF 页面内容保持原样。

![书香课堂](evidence/theme/scholar-lecture.jpg)

![书香设置](evidence/theme/scholar-home.jpg)

## 如何测试

1. 打开开发前端 `http://127.0.0.1:5173/`，页面上方选择「书香」。课堂导航、练习与学习资料页也有相同切换入口。
2. 输入模型名称、课程问题或练习答案后切换主题，确认内容保留；选择「轻盈」可恢复原风格。
3. 刷新页面或打开其他页面，确认外观选择保留。刷新仍遵循原业务草稿规则，主题记忆不会使练习答案新增刷新持久化。
4. 在课堂打开教材，滚动讲义并检查标题、段落、公式、表格及代码；缩窄窗口检查导航换行和控件是否可用。

当前前端使用 `/api` 代理连接本机后端 `127.0.0.1:8000`。若开发服务已关闭，在仓库根目录运行 `.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000`；在 `frontend` 目录运行 `VITE_API_BASE_URL=/api npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`。

## 实现与修复

- 新增 `appearanceStore` 和 `ThemeSwitcher`，以 `data-theme` 和独立 CSS 实现整个平台的外观切换，业务页面不会因主题重挂。
- 偏好键为 `professorai-appearance-v1`，只保存 `classic` / `scholar`；启动前应用偏好，避免先显示原主题再切换。无效偏好回到默认，存储受限时仍可切换，同源标签页同步外观。
- 增加导航换行，避免新增切换器挤出教材及页面入口；调整短屏设置卡片对齐，保证顶部和底部可滚动到达。
- 修正旧样式对新主题代码块的优先级覆盖，统一代码、引用、表格与问答的配色。
- HTML 语言改为 `zh-CN`，切换器提供选中状态、说明和键盘操作。
- 本阶段用户已授权 UI 修改，上一阶段全前端哈希冻结测试收窄为前端 API 模块；历史快照没有改写。

## 验收结果

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 前端测试 | 21 项通过，含默认、偏好异常、存储受限、跨标签页同步、模型草稿与练习答案保留 | [frontend-tests.txt](evidence/theme/frontend-tests.txt) |
| lint / TypeScript / Vite 构建 | 通过 | [frontend-lint.txt](evidence/theme/frontend-lint.txt)、[frontend-build.txt](evidence/theme/frontend-build.txt) |
| 后端回归 | 52 项通过；依赖弃用提示仍存在 | [backend-tests.txt](evidence/theme/backend-tests.txt) |
| 原有文档及兼容性 | 41 份 MD 哈希相同；后端及前端 API 源码无改动；main 保持原提交 | [compatibility.json](evidence/theme/compatibility.json) |
| 浏览器 | 1280×720 桌面、390×844 手机及 320×568 设置页检查通过；已访问全部四个页面；验证主题刷新记忆、Space 切换、草稿保留、问答、PDF、公式、代码、表格和长文滚动；未捕获 warn/error | [browser-checks.json](evidence/theme/browser-checks.json) |

浏览器使用隔离临时数据库、示例讲义、示例 PDF 和确定性的本地模型替身，调用真实前端与后端服务。未修改日常课程、教材、模型配置，也未触发付费模型请求。截图为此隔离环境的效果，临时测试服务交付后关闭。

![手机练习](evidence/theme/scholar-practice-mobile.jpg)

## 使用边界

主题偏好按浏览器和站点保存，不能跨设备同步；浏览器禁止存储时刷新回到默认。衬线字体来自本机系统，不同操作系统会有细微排版差异。没有增加远程字体、图片、依赖或外观 API。
