# 书香主题木纹补充交付

日期：2026-10-08。分支：`codex/scholarly-theme`。基线：`940a52d`。

## 本次要求与施工标准

用户要求在书香界面「加点木质纹理」。采用浅橡木色与细长木纹，保留圆角、松绿色控件和玻璃层次。木纹用于侧栏、设置页背景、讲义及 PDF 工具栏、问答头部与输入区；正文、练习内容和 PDF 页面继续保持清爽底色。仅增强书香主题，切回轻盈时应完全还原。

## 交付

新增本地 SVG 木纹素材 `frontend/src/assets/wood-grain.svg`，使用曲线、静态纹理位移和不同透明度生成木纤维。通过书香主题的 CSS 背景叠加暖白遮罩，侧栏较明显、工具区域更轻。没有增加远程资源、脚本、动画或依赖；SVG 无交互，不覆盖控件。

![桌面效果](evidence/wood/desktop.jpg)

![设置页面](evidence/wood/home.jpg)

## 验证结果

- 前端既有 21 项测试通过：[测试记录](evidence/wood/frontend-tests.txt)。TypeScript 与 Vite 生产构建通过：[构建记录](evidence/wood/frontend-build.txt)。这是 CSS 与静态素材修改，没有新增业务测试。
- 浏览器检查 1280×720 桌面和 390×844 手机布局：木纹正常显示、无页面横向溢出；正文无木纹；切回轻盈后侧栏背景图片为 `none`；浏览器无 warn/error。详见 [浏览器记录](evidence/wood/browser-checks.json)。
- 43 份已有 MD、后端、前端 API 模块及 main 未修改；本次仅新增本交付文档及证据。
- 使用隔离示例教材验证，未修改日常课程、模型配置或触发付费模型；临时预览服务已关闭。

## 查看方式

打开 `http://127.0.0.1:5173/lecture`，选择「书香」即可看到；若页面仍显示旧样式，刷新一次。模型设置页也有同样的主题切换入口。

![手机效果](evidence/wood/mobile.jpg)
