# 课程归档与删除：本地分支合并记录

日期：2026-10-13。

课程生命周期功能、此前 S0/S1 兼容修复及其原始交付证据提交为 `74f390f`。工作分支 `codex/s1-compatibility-fixes` 随后合入当时最新的 `origin/main` 两项部署提交；本地 `main` 从 `1664129` 快进到该工作分支。最终以 `git rev-parse main codex/s1-compatibility-fixes` 核对两者相同。本次没有推送远端，也没有重启用户正在运行的 8001 后端和 5173 前端。

前端开发代理 `frontend/vite.config.ts` 已按用户实际后端端口改为 `127.0.0.1:8001`。旧交付文档记载的 8000 是当时测试环境配置；本记录反映当前源码。运行中的两项服务仍来自旧工作树 `8274`，合并 Git 分支不会让已启动的页面自动出现删除菜单。

合入 `origin/main` 后的验证使用隔离临时数据库、假凭据和既有本机依赖：

|验证|结果|原始证据|
|---|---|---|
|`python3 docs/evidence/lecture-lifecycle-2026-10-11/run_validation.py backend --label merge-2026-10-13`|131 passed，退出 0|`docs/evidence/lecture-lifecycle-2026-10-11/backend-merge-2026-10-13.log`|
|`python3 docs/evidence/lecture-lifecycle-2026-10-11/run_validation.py frontend --label merge-2026-10-13`|49 passed、lint 通过、build 通过，退出 0|同目录下 `frontend-merge-2026-10-13-{1,2,3}.log`|

本地 `main` 合并前已有未提交的旧版 QA 改动。原始内容和暂存状态保存在 Git stash `686149224cadace61e884c9ea649d8cb09db09bb`，说明为 `Preserve main QA work before lecture lifecycle merge 2026-10-13`。尝试应用到新版时，旧问答接口与新版章节 ID、任务管理和生命周期访问控制发生冲突；未把冲突结果留在 `main`。QA 改动仍需单独迁移到新版，不能把该 stash 直接应用为可运行代码。

原本地 `.env` 文件在快进前移开，合并后原样移回；它现在被 `.gitignore` 忽略，`git ls-files .env` 为空。原本地数据库及其他忽略文件仍在原处。本次没有升级用户业务库或清理任何用户数据。
